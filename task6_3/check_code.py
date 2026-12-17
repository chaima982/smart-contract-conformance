"""eth_getCode at both ends of the window (and right after deployment) via the RPC in approche3/.env (not printed)."""
import os, json, hashlib, requests
P = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
url = [l.split("=", 1)[1].strip().strip('"') for l in open(os.path.join(P, "approche3", ".env")) if l.startswith("ETH_RPC_URL")][0]
A = "0x75228DcE4D82566d93068A8D5d49435216551599"
info = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "augur_extraction", "extraction_info.json")))
res = {}
for b in (5926230, info["fromBlock"], info["toBlock"]):
    code = requests.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "eth_getCode", "params": [A, hex(b)]}, timeout=60).json()["result"]
    res[b] = {"bytes": (len(code) - 2) // 2, "sha256": hashlib.sha256(code.encode()).hexdigest()}
res["identical"] = len({v["sha256"] for k, v in res.items() if k != "identical"}) == 1
json.dump(res, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "getcode_check.json"), "w"), indent=1, default=str)
print(json.dumps(res, indent=1, default=str))
