"""Approach 3 (needs the network): extend the Augur block range (both directions, 20,000 blocks per step, never before the deployment
block 5,926,229, at most ~200,000 blocks) until R5 has >=10 applicable checks (fills whose OrderCreated is in the window).
Same decoding and CSV formats as the original script (original_scripts/extract_original.py). No API key is printed.
Writes data/raw_logs.csv, data/decoded_events.csv and data/extraction_info.json.
Run:  python approach3_augur/extract_augur_events.py"""
import os, sys, json, csv
from datetime import datetime, timezone
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
from net_common import get_logs, h
from web3 import Web3
from web3._utils.events import get_event_data
from hexbytes import HexBytes
ADDRESS = "0x75228DcE4D82566d93068A8D5d49435216551599"
LO0, HI0, STEP, CAP, DEPLOY = 6_008_149, 6_009_358, 20_000, 200_000, 5_926_229
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"); os.makedirs(OUT, exist_ok=True)
abi = json.load(open(os.path.join(OUT, "abi.json"), encoding="utf-8"))
w3 = Web3()
EV = {Web3.keccak(text=e["name"] + "(" + ",".join(i["type"] for i in e["inputs"]) + ")").hex().replace("0x", "").lower(): e
      for e in abi if e.get("type") == "event"}
def decode(lg):
    ev = EV.get(lg["topics"][0].replace("0x", "").lower()) if lg["topics"] else None
    if not ev: return "UNKNOWN", {}
    entry = {"address": Web3.to_checksum_address(lg["address"]), "topics": [HexBytes(t) for t in lg["topics"]],
             "data": HexBytes(lg["data"]), "blockNumber": h(lg["blockNumber"]), "transactionHash": HexBytes(lg["transactionHash"]),
             "transactionIndex": h(lg["transactionIndex"]), "blockHash": HexBytes(lg.get("blockHash") or b"\0" * 32), "logIndex": h(lg["logIndex"])}
    try: return ev["name"], dict(get_event_data(w3.codec, ev, entry)["args"])
    except Exception: return "UNKNOWN", {}
cache = {}
def fetch(a, b):
    if (a, b) not in cache:
        print(f"Blocks {a}-{b} ...", flush=True); cache[(a, b)] = get_logs(ADDRESS, a, b)
    return cache[(a, b)]
lo, hi, windows = LO0, HI0, [(LO0, HI0)]
while True:
    raw = sorted({(lg["transactionHash"], h(lg["logIndex"])): lg for w in windows for lg in fetch(*w)}.values(),
                 key=lambda l: (h(l["blockNumber"]), h(l["logIndex"])))
    dec = [decode(lg) for lg in raw]
    created = {a["orderId"] for n, a in dec if n == "OrderCreated"}
    filled = {a["orderId"] for n, a in dec if n == "OrderFilled"}
    applicable = len(filled & created)
    print(f"  window {lo}-{hi}: logs={len(raw)} filled orders={len(filled)} with creation in window={applicable}", flush=True)
    if applicable >= 10 or hi - lo + 1 >= CAP: break
    nlo, nhi = max(DEPLOY, lo - STEP), hi + STEP
    if nlo < lo: windows.append((nlo, lo - 1))
    windows.append((hi + 1, nhi)); lo, hi = nlo, nhi
ts = lambda lg: datetime.fromtimestamp(h(lg["timeStamp"]), tz=timezone.utc).isoformat()
with open(os.path.join(OUT, "raw_logs.csv"), "w", newline="", encoding="utf-8-sig") as rf, \
     open(os.path.join(OUT, "decoded_events.csv"), "w", newline="", encoding="utf-8-sig") as df_:
    rw = csv.DictWriter(rf, ["blockNumber", "timeStamp", "transactionHash", "transactionIndex", "logIndex", "address", "topics", "data"])
    dw = csv.DictWriter(df_, ["case_id", "activity", "timestamp", "block_number", "transaction_hash", "log_index", "event_args"])
    rw.writeheader(); dw.writeheader(); ndec = 0
    for lg, (name, args) in zip(raw, dec):
        rw.writerow({"blockNumber": h(lg["blockNumber"]), "timeStamp": ts(lg), "transactionHash": lg["transactionHash"],
                     "transactionIndex": h(lg["transactionIndex"]), "logIndex": h(lg["logIndex"]), "address": lg["address"],
                     "topics": json.dumps(lg["topics"]), "data": lg["data"]})
        if name != "UNKNOWN":
            ndec += 1
            dw.writerow({"case_id": lg["transactionHash"], "activity": name, "timestamp": ts(lg), "block_number": h(lg["blockNumber"]),
                         "transaction_hash": lg["transactionHash"], "log_index": h(lg["logIndex"]),
                         "event_args": json.dumps(args, default=str, ensure_ascii=False)})
from collections import Counter
info = {"address": ADDRESS, "fromBlock": lo, "toBlock": hi, "blocks": hi - lo + 1, "deployment_block": DEPLOY,
        "raw_logs": len(raw), "decoded": ndec, "decoding_coverage": round(ndec / max(1, len(raw)), 4),
        "events_per_name": dict(Counter(n for n, _ in dec)), "filled_orders": len(filled), "created_orders": len(created),
        "filled_with_creation_in_window": applicable}
json.dump(info, open(os.path.join(OUT, "extraction_info.json"), "w"), indent=1)
print(json.dumps(info, indent=1)); print("DONE")
