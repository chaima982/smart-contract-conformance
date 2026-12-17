"""Task 1 (network part): extract the SaleClockAuction events over a long block range via Etherscan v2 getLogs,
decode them with approche1_v1/abi.json, and fill `resource` (tx.from) with eth_getTransactionByHash (batched JSON-RPC).
Adapted copy of approche1_v1/extract.py (the original is unchanged). No API key is printed.
Run:  approche3/.venv/Scripts/python.exe experiments/task1/task1_extract_long.py"""
import os, sys, json, time, requests, pandas as pd
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from net_common import get_logs, decode, meta, PROJECT, _req

ADDRESS = "0xb1690C08E213a35Ed9bAb7B318DE14420FB57d8C"
START, STEP, CAP, TARGET = 8_000_000, 20_000, 400_000, 40
OUT = os.path.dirname(os.path.abspath(__file__))
abi = json.load(open(os.path.join(PROJECT, "approche1_v1", "abi.json"), encoding="utf-8"))


def rpc_url():
    for line in open(os.path.join(PROJECT, "approche3", ".env"), encoding="utf-8"):
        if line.strip().startswith("ETH_RPC_URL"):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def tx_senders(hashes):
    """tx hash -> from address, via batched eth_getTransactionByHash. Empty string if unavailable."""
    url, out, hashes = rpc_url(), {}, sorted(set(hashes))
    if not url:
        return out
    for i in range(0, len(hashes), 50):
        chunk = hashes[i:i + 50]
        body = [{"jsonrpc": "2.0", "id": k, "method": "eth_getTransactionByHash", "params": [hx]} for k, hx in enumerate(chunk)]
        for attempt in range(6):
            try:
                res = requests.post(url, json=body, timeout=60).json()
                if isinstance(res, list) and all("result" in r for r in res):
                    for r in res:
                        if r["result"]:
                            out[chunk[r["id"]]] = r["result"]["from"]
                    break
            except Exception:
                pass
            time.sleep(1 + attempt)
        time.sleep(0.25)
    return out


rows, end = [], START - 1
while True:
    a, b = end + 1, end + STEP
    print(f"Blocks {a}-{b} ...", flush=True)
    raw = get_logs(ADDRESS, a, b)
    for lg, dec in zip(raw, decode(raw, abi)):
        if dec is None:
            continue
        name, args = dec
        m = meta(lg)
        rows.append({"case_id": str(args.get("tokenId", "GLOBAL")), "activity": name,
                     "timestamp": pd.to_datetime(m["timestamp_s"], unit="s", utc=True), "resource": "",
                     "transaction_id": m["transaction_id"], "block_number": m["block_number"], "log_index": m["log_index"],
                     "details": json.dumps({k: str(v) for k, v in args.items()})})
    end = b
    df = pd.DataFrame(rows)
    multi = int((df.groupby("case_id").size() >= 2).sum()) if len(df) else 0
    print(f"  events={len(df)} traces={df.case_id.nunique() if len(df) else 0} traces>=2 events={multi}", flush=True)
    if multi >= TARGET or end - START + 1 >= CAP:
        break

print(f"Fetching tx senders for {df.transaction_id.nunique()} transactions ...", flush=True)
senders = tx_senders(df.transaction_id.tolist())
from web3 import Web3
df["resource"] = df.transaction_id.map(senders).fillna("").map(lambda x: Web3.to_checksum_address(x) if x else "")
df["transaction_id"] = df.transaction_id.str.replace("0x", "", n=1)  # same format as auction_logs.csv
df = df.sort_values(["timestamp", "block_number", "log_index"])
df.to_csv(os.path.join(OUT, "auction_logs_long.csv"), index=False, encoding="utf-8-sig")


def block_date(n):
    body = {"jsonrpc": "2.0", "id": 1, "method": "eth_getBlockByNumber", "params": [hex(n), False]}
    for attempt in range(8):
        try:
            blk = requests.post(rpc_url(), json=body, timeout=60).json()["result"]
            break
        except Exception:
            time.sleep(2 + 2 * attempt)
    return str(pd.to_datetime(int(blk["timestamp"], 16), unit="s", utc=True))


sizes = df.groupby("case_id").size()
info = {"address": ADDRESS, "fromBlock": START, "toBlock": end,
        "fromBlock_date_utc": block_date(START), "toBlock_date_utc": block_date(end),
        "first_event_utc": str(df.timestamp.min()), "last_event_utc": str(df.timestamp.max()),
        "events": len(df), "events_per_activity": df.activity.value_counts().to_dict(),
        "traces": int(df.case_id.nunique()), "traces_with_2plus_events": int((sizes >= 2).sum()),
        "variants": int(df.groupby("case_id").activity.apply(lambda s: ">".join(s)).nunique()),
        "resource_filled": int((df.resource != "").sum()),
        "source": "Etherscan v2 getLogs (page/offset=1000, 0.25 s pause) decoded with approche1_v1/abi.json; resource = tx.from via eth_getTransactionByHash"}
json.dump(info, open(os.path.join(OUT, "extraction_info.json"), "w"), indent=1, default=str)
print(json.dumps(info, indent=1, default=str))
print("DONE task1 extraction")
