# Original extraction script (approach 1)

`extract.py` is the first extraction used in Section 4.3 of the thesis: blocks 8,000,000 to 8,000,200 of the Ethereum main network (201 blocks, 41 token traces, one event each). Its output corresponds to `../data/auction_logs_first_window.csv`.

It reads the contract ABI from `abi.json` in the working directory and needs an RPC key in the environment:

```
cd approach1_auction/data
export ALCHEMY_API_KEY=<your key>     # PowerShell: $env:ALCHEMY_API_KEY="<your key>"
python ../original_scripts/extract.py
```

No key is stored in this repository. The longer extraction (20,000 blocks) is `../extract_auction_events.py`.
