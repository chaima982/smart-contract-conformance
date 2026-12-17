
import csv
import json
import os
import time
import requests

from datetime import datetime, timezone
from web3 import Web3
from web3._utils.events import get_event_data

# ==========================================================
# CONFIGURATION
# ==========================================================

CONTRACT_ADDRESS = Web3.to_checksum_address(
    "0x75228DcE4D82566d93068A8D5d49435216551599"
)

API_KEY = os.getenv("ETHERSCAN_API_KEY")
RPC_URL = os.getenv("ETH_RPC_URL")

API_URL = "https://api.etherscan.io/v2/api"
CHAIN_ID = 1

START_BLOCK = 6008149
MAX_BLOCKS = 1000
CHUNK_SIZE = 1000
PAGE_SIZE = 1000
MIN_CHUNK_SIZE = 1

OUTPUT_DIR = "augur_extraction"
os.makedirs(OUTPUT_DIR, exist_ok=True)

RAW_FILE = os.path.join(OUTPUT_DIR, "raw_logs.csv")
DECODED_FILE = os.path.join(OUTPUT_DIR, "decoded_events.csv")
ABI_FILE = os.path.join(OUTPUT_DIR, "abi.json")
CHECKPOINT_FILE = os.path.join(OUTPUT_DIR, "checkpoint.json")

if not API_KEY or not RPC_URL:
    raise RuntimeError(
        "Set ETHERSCAN_API_KEY and ETH_RPC_URL."
    )

session = requests.Session()
w3 = Web3(
    Web3.HTTPProvider(RPC_URL, request_kwargs={"timeout": 60})
)


# ==========================================================
# ETHERSCAN
# ==========================================================

def etherscan_request(params):
    response = session.get(
        API_URL,
        params={
            **params,
            "chainid": CHAIN_ID,
            "apikey": API_KEY
        },
        timeout=60
    )
    response.raise_for_status()
    data = response.json()

    if data.get("status") == "1":
        return data.get("result", [])

    message = str(data.get("message", ""))
    result = data.get("result", "")
    combined = f"{message} {result}".lower()

    if "no records found" in combined:
        return []

    # The caller can split the requested block range.
    if (
        "result window is too large" in combined
        or "page" in combined and "offset" in combined
        and "10000" in combined
    ):
        raise ValueError("RANGE_TOO_LARGE")

    raise RuntimeError(
        "Etherscan error: " +
        json.dumps(data, ensure_ascii=False)
    )


def get_abi():
    path_exists = os.path.exists(ABI_FILE)

    if path_exists:
        with open(ABI_FILE, encoding="utf-8") as f:
            cached = json.load(f)
        if isinstance(cached, list):
            return cached

    result = etherscan_request({
        "module": "contract",
        "action": "getabi",
        "address": CONTRACT_ADDRESS
    })

    if isinstance(result, str):
        result = json.loads(result)

    if not isinstance(result, list):
        raise RuntimeError("ABI not found or invalid.")

    with open(ABI_FILE, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)

    return result


# ==========================================================
# EXTRACTION WITH PAGINATION AND AUTOMATIC RANGE SPLITTING
# ==========================================================

def get_logs(from_block, to_block):
    """Split the range if Etherscan rejects an oversized request."""
    try:
        logs = []
        page = 1

        while True:
            result = etherscan_request({
                "module": "logs",
                "action": "getLogs",
                "address": CONTRACT_ADDRESS,
                "fromBlock": from_block,
                "toBlock": to_block,
                "page": page,
                "offset": PAGE_SIZE
            })

            logs.extend(result)

            if len(result) < PAGE_SIZE:
                return logs

            page += 1

            # Conservative Etherscan pagination limit.
            if page * PAGE_SIZE > 10000:
                raise ValueError("RANGE_TOO_LARGE")

            time.sleep(0.2)

    except ValueError as exc:
        if "RANGE_TOO_LARGE" not in str(exc):
            raise

        if from_block >= to_block:
            raise RuntimeError(
                f"Too many results at block {from_block}. "
                "The request cannot be split any further."
            )

        middle = (from_block + to_block) // 2

        print(
            f"Range too large: {from_block}-{to_block}. "
            "Splitting into two subranges."
        )

        left = get_logs(from_block, middle)
        right = get_logs(middle + 1, to_block)

        return left + right


# ==========================================================
# EVENT DECODING
# ==========================================================

def hex_to_int(value):
    """Convert a hexadecimal or integer value to int."""
    if value is None or value == "" or value == "0x":
        return 0

    if isinstance(value, int):
        return value

    value = str(value).strip()

    if value.lower().startswith("0x"):
        if value.lower() == "0x":
            return 0
        return int(value, 16)

    return int(value)


def decode_log(log, event_abis):
    topics = log.get("topics", [])
    if not topics:
        return "UNKNOWN", {}

    topic0 = topics[0].lower()

    for event_abi in event_abis:
        signature = (
            event_abi["name"] + "(" +
            ",".join(x["type"] for x in event_abi["inputs"]) + ")"
        )
        expected = Web3.keccak(text=signature).hex().lower()

        if not expected.startswith("0x"):
            expected = "0x" + expected

        if expected != topic0:
            continue

        try:
            decoded = get_event_data(w3.codec, event_abi, log)
            return event_abi["name"], dict(decoded["args"])
        except Exception as exc:
            print(f"Could not decode {signature}: {exc}")
            return "UNKNOWN", {}

    return "UNKNOWN", {}


# ==========================================================
# FILES AND CHECKPOINT RESUMPTION
# ==========================================================

RAW_FIELDS = [
    "blockNumber", "timeStamp", "transactionHash",
    "transactionIndex", "logIndex", "address", "topics", "data"
]

DECODED_FIELDS = [
    "case_id", "activity", "timestamp", "block_number",
    "transaction_hash", "log_index", "event_args"
]



def save_checkpoint(next_block):
    temporary = CHECKPOINT_FILE + ".tmp"

    with open(temporary, "w", encoding="utf-8") as f:
        json.dump({"next_block": next_block}, f)
        f.flush()
        os.fsync(f.fileno())

    for attempt in range(5):
        try:
            os.replace(temporary, CHECKPOINT_FILE)
            return
        except PermissionError:
            if attempt == 4:
                # Fallback: write directly to the checkpoint file.
                with open(CHECKPOINT_FILE, "w", encoding="utf-8") as f:
                    json.dump({"next_block": next_block}, f)
                if os.path.exists(temporary):
                    os.remove(temporary)
                return
            time.sleep(1)


def load_checkpoint():
    if os.path.exists(CHECKPOINT_FILE):
        with open(CHECKPOINT_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return max(START_BLOCK, int(data["next_block"]))

    # First run: start at the requested block.
    return START_BLOCK


def block_timestamp_cache():
    return {}


def main():
    print("1. Connecting to Ethereum...")

    if not w3.is_connected():
        raise RuntimeError("Could not connect to the RPC endpoint.")

    print("2. Loading the ABI...")
    abi = get_abi()
    event_abis = [x for x in abi if x.get("type") == "event"]
    print(f"Events in ABI: {len(event_abis)}")
    start_block = load_checkpoint()
    latest_block = min(
        w3.eth.block_number,
        start_block + MAX_BLOCKS - 1
    )


    print(f"Latest block: {latest_block}")
    print(f"Resuming from block: {start_block}")

    if start_block > latest_block:
        print("No new blocks to process.")
        return

    raw_exists = os.path.exists(RAW_FILE) and os.path.getsize(RAW_FILE) > 0
    decoded_exists = (
        os.path.exists(DECODED_FILE)
        and os.path.getsize(DECODED_FILE) > 0
    )

    timestamp_cache = block_timestamp_cache()
    total_logs = 0
    total_decoded = 0

    # Append mode: preserve existing data.
    with open(RAW_FILE, "a", newline="", encoding="utf-8-sig") as raw_f, \
         open(DECODED_FILE, "a", newline="", encoding="utf-8-sig") as dec_f:

        raw_writer = csv.DictWriter(raw_f, fieldnames=RAW_FIELDS)
        dec_writer = csv.DictWriter(dec_f, fieldnames=DECODED_FIELDS)

        if not raw_exists:
            raw_writer.writeheader()

        if not decoded_exists:
            dec_writer.writeheader()

        while start_block <= latest_block:
            end_block = min(
                start_block + CHUNK_SIZE - 1,
                latest_block
            )

            print(f"Blocks {start_block} to {end_block}...")

            try:
                logs = get_logs(start_block, end_block)
            except Exception as exc:
                print(f"Error: {exc}")
                print(
                    "Previously processed blocks are preserved. "
                    "Fix the error and run the script again."
                )
                raise

            # Write results before advancing the checkpoint.
            for log in logs:
                block_number = hex_to_int(log["blockNumber"])
                timestamp = ""

                try:
                    if block_number not in timestamp_cache:
                        block = w3.eth.get_block(block_number)
                        timestamp_cache[block_number] = datetime.fromtimestamp(
                            block["timestamp"], tz=timezone.utc
                        ).isoformat()

                    timestamp = timestamp_cache[block_number]
                except Exception:
                    pass

                tx_hash = log.get("transactionHash", "")
                log_index = hex_to_int(log.get("logIndex", "0x0"))

                raw_writer.writerow({
                    "blockNumber": block_number,
                    "timeStamp": timestamp,
                    "transactionHash": tx_hash,
                    "transactionIndex": hex_to_int(
                        log.get("transactionIndex", "0x0")
                    ),
                    "logIndex": log_index,
                    "address": log.get("address", ""),
                    "topics": json.dumps(log.get("topics", [])),
                    "data": log.get("data", "")
                })

                event_name, args = decode_log(log, event_abis)

                if event_name != "UNKNOWN":
                    dec_writer.writerow({
                        "case_id": tx_hash,
                        "activity": event_name,
                        "timestamp": timestamp,
                        "block_number": block_number,
                        "transaction_hash": tx_hash,
                        "log_index": log_index,
                        "event_args": json.dumps(
                            args, default=str, ensure_ascii=False
                        )
                    })
                    total_decoded += 1

            # Flush writes before saving progress.
            raw_f.flush()
            dec_f.flush()

            total_logs += len(logs)

            # This range is complete: save the next block to process.
            start_block = end_block + 1
            save_checkpoint(start_block)

            print(
                f"Logs : {len(logs)} | "
                f"Session total: {total_logs} | "
                f"Decoded events: {total_decoded}"
            )

            time.sleep(0.25)

    print("\nExtraction complete.")
    print(f"Raw logs in this session: {total_logs}")
    print(f"Decoded events in this session: {total_decoded}")
    print(f"Raw CSV: {RAW_FILE}")
    print(f"Decoded CSV: {DECODED_FILE}")
    print(f"Checkpoint: {CHECKPOINT_FILE}")


if __name__ == "__main__":
    main()
