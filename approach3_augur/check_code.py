"""Approach 3 (needs the network): eth_getCode of the Augur contract right after deployment and at both ends of the
block window, to check that the bytecode did not change. RPC URL from ETH_RPC_URL (never printed).
Writes results/getcode_check.json.  Run:  python approach3_augur/check_code.py"""
import os, sys, json, hashlib, requests
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "common"))
from net_common import env_value
url = env_value("ETH_RPC_URL")
A = "0x75228DcE4D82566d93068A8D5d49435216551599"
info = json.load(open(os.path.join(HERE, "data", "extraction_info.json")))
res = {}
for b in (5926230, info["fromBlock"], info["toBlock"]):
    code = requests.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "eth_getCode", "params": [A, hex(b)]}, timeout=60).json()["result"]
    res[b] = {"bytes": (len(code) - 2) // 2, "sha256": hashlib.sha256(code.encode()).hexdigest()}
res["identical"] = len({v["sha256"] for k, v in res.items() if k != "identical"}) == 1
json.dump(res, open(os.path.join(HERE, "results", "getcode_check.json"), "w"), indent=1, default=str)
print(json.dumps(res, indent=1, default=str))
