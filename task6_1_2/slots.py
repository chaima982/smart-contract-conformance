import sys
env={}
for l in open(sys.argv[1]):
    if '=' in l: k,v=l.strip().split('=',1); env[k]=v.strip().strip('"')
from web3 import Web3
w3=Web3(Web3.HTTPProvider(env['ETH_RPC_URL']))
A='0xd7a14019aeeBa25E676a1b596Bb19B6f37Db74d2'
for i in range(4):
    v=w3.eth.get_storage_at(A,i,block_identifier=6029358); print(i,v.hex())
name=None
for i in range(4):
    v=w3.eth.get_storage_at(A,i,block_identifier=6029358)
    t=v.rstrip(b'\0')
    if t and all(32<=c<127 for c in t): name=v; print('name',t)
abi=[{"name":"lookup","type":"function","stateMutability":"view","inputs":[{"name":"_key","type":"bytes32"}],"outputs":[{"name":"","type":"address"}]}]
c=w3.eth.contract(address='0xb3337164E91B9F05C87C7662C7AC684E8e0ff3E7',abi=abi)
for b in (5988149,6029358): print(b,c.functions.lookup(name).call(block_identifier=b))
