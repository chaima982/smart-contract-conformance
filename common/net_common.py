"""Shared helpers: Etherscan v2 getLogs with pagination + ABI decoding. No key is printed."""
import os, time, json, requests
from web3 import Web3
from web3._utils.events import get_event_data
from hexbytes import HexBytes

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)        # root of this repository
PROJECT = os.path.dirname(REPO)     # folder that contains the repository (thesis project)
ENV_FILES = [os.path.join(REPO, ".env"), os.path.join(PROJECT, "approche3", ".env")]


def env_value(name):
    """Read a setting from the environment, then from .env at the repository root,
    then from ../approche3/.env (thesis project layout). The value is never printed."""
    if os.getenv(name):
        return os.getenv(name)
    for env in ENV_FILES:
        if os.path.exists(env):
            for line in open(env, encoding="utf-8"):
                if line.strip().startswith(name + "="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit(f"{name} not found: set it as an environment variable or in a .env file (see README)")
API_URL = "https://api.etherscan.io/v2/api"

def load_key():
    return env_value("ETHERSCAN_API_KEY")

KEY = None
def _req(params):
    global KEY
    KEY = KEY or load_key()
    p = dict(params, chainid=1, apikey=KEY)
    for attempt in range(8):
        try:
            r = requests.get(API_URL, params=p, timeout=60).json()
        except Exception as e:
            time.sleep(2 + attempt); continue
        time.sleep(0.25)
        msg = str(r.get("message", "")) + str(r.get("result", ""))[:80]
        if r.get("status") == "1": return r["result"]
        if "No records found" in msg: return []
        if "rate limit" in msg.lower() or "Max calls" in msg: time.sleep(1.5); continue
        raise RuntimeError("Etherscan error: " + str(r.get("message")) + " " + str(r.get("result"))[:200])
    raise RuntimeError("Etherscan: too many retries")

def get_logs(address, from_block, to_block):
    """All logs of `address` in [from_block, to_block]; splits the range when it holds too many logs."""
    out, page = [], 1
    while True:
        res = _req({"module": "logs", "action": "getLogs", "address": address, "fromBlock": from_block,
                    "toBlock": to_block, "page": page, "offset": 1000})
        out += res
        if len(res) < 1000: return out
        page += 1
        if page > 10:  # Etherscan caps page*offset at 10,000: split the window
            mid = (from_block + to_block) // 2
            return get_logs(address, from_block, mid) + get_logs(address, mid + 1, to_block)

def h(x):
    return int(x, 16) if x and x != "0x" else 0

def decode(raw, abi):
    w3 = Web3()
    events = {Web3.keccak(text=f"{e['name']}({','.join(i['type'] for i in e['inputs'])})").hex().replace("0x", ""): e
              for e in abi if e.get("type") == "event"}
    rows = []
    for lg in raw:
        t0 = lg["topics"][0].replace("0x", "") if lg["topics"] else None
        ev = events.get(t0)
        if ev is None:
            rows.append(None); continue
        entry = {"address": Web3.to_checksum_address(lg["address"]), "topics": [HexBytes(t) for t in lg["topics"]],
                 "data": HexBytes(lg["data"]), "blockNumber": h(lg["blockNumber"]),
                 "transactionHash": HexBytes(lg["transactionHash"]), "transactionIndex": h(lg["transactionIndex"]),
                 "blockHash": HexBytes(lg["blockHash"]) if lg.get("blockHash") else HexBytes(b"\0" * 32),
                 "logIndex": h(lg["logIndex"])}
        try:
            d = get_event_data(w3.codec, ev, entry)
            rows.append((ev["name"], {k: (v.hex() if isinstance(v, (bytes, bytearray)) else v) for k, v in dict(d["args"]).items()}))
        except Exception:
            rows.append(None)
    return rows

def meta(lg):
    return {"block_number": h(lg["blockNumber"]), "log_index": h(lg["logIndex"]),
            "transaction_id": lg["transactionHash"], "timestamp_s": h(lg["timeStamp"])}
