import json,sys,urllib.request
env={}
for l in open(sys.argv[1]):
    if '=' in l: k,v=l.strip().split('=',1); env[k]=v.strip().strip('"')
from web3 import Web3
w3=Web3(Web3.HTTPProvider(env['ETH_RPC_URL']))
aug=w3.eth.contract(address='0x75228DcE4D82566d93068A8D5d49435216551599',abi=[{"name":"lookup","type":"function","stateMutability":"view","inputs":[{"name":"_key","type":"bytes32"}],"outputs":[{"name":"","type":"address"}]}])
ctl_abi=[{"name":"getController","type":"function","stateMutability":"view","inputs":[],"outputs":[{"name":"","type":"address"}]}]
ctl=w3.eth.contract(address='0x75228DcE4D82566d93068A8D5d49435216551599',abi=ctl_abi).functions.getController().call(block_identifier=6029358)
print('controller',ctl)
aug=w3.eth.contract(address=ctl,abi=aug.abi)
res={}
for name in ["CreateOrder","FillOrder","CancelOrder","Orders","Trade","Order"]:
    k=name.encode().ljust(32,b'\0')
    for b in (5988149,6029358):
        try: res[f"{name}@{b}"]=aug.functions.lookup(k).call(block_identifier=b)
        except Exception as e: res[f"{name}@{b}"]="ERR "+type(e).__name__
print(json.dumps(res,indent=1))
