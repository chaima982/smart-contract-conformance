import json,sys,urllib.request,os
env={}
for l in open(sys.argv[1]):
    if '=' in l: k,v=l.strip().split('=',1); env[k]=v.strip().strip('"')
addr=sys.argv[2]; out=sys.argv[3]
u=f"https://api.etherscan.io/v2/api?chainid=1&module=contract&action=getsourcecode&address={addr}&apikey={env['ETHERSCAN_API_KEY']}"
d=json.load(urllib.request.urlopen(u,timeout=60))
r=d['result'][0]
open(out,'w',encoding='utf-8').write(r['SourceCode'])
print(r['ContractName'],r['CompilerVersion'],r['OptimizationUsed'],len(r['SourceCode']))
