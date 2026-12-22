import os
import json
import pandas as pd
from web3 import Web3
from pm4py.objects.log.obj import EventLog, Trace, Event
from pm4py.objects.log.exporter.xes import exporter as xes_exporter

from web3 import Web3


# The Alchemy key is read from the environment, never written in the code:
#   ALCHEMY_API_KEY=<your key>   (PowerShell: $env:ALCHEMY_API_KEY="<your key>")
ALCHEMY_API_KEY = os.environ.get("ALCHEMY_API_KEY", "")  # set it in the environment; never commit a key
RPC_URL = f"https://eth-mainnet.g.alchemy.com/v2/{ALCHEMY_API_KEY}" if ALCHEMY_API_KEY else ""


ADDRESS = "0xb1690C08E213a35Ed9bAb7B318DE14420FB57d8C"


FROM_BLOCK = 8000000 #26189349
TO_BLOCK_RAW ="8000200" #latest
w3 = Web3(Web3.HTTPProvider(RPC_URL))

if not w3.is_connected():
    raise ConnectionError("Connexion RPC impossible. Vérifie l'URL.")

print("Connexion réussie !")

if not RPC_URL or not ADDRESS:
    raise ValueError("Configure RPC_URL et CONTRACT_ADDRESS ")

w3 = Web3(Web3.HTTPProvider(RPC_URL))

if not w3.is_connected():
    raise ConnectionError("Connexion RPC impossible. Vérifie RPC_URL.")

with open("abi.json", "r", encoding="utf-8") as f:
    abi = json.load(f)

contract = w3.eth.contract(
    address=Web3.to_checksum_address(ADDRESS),
    abi=abi
)

to_block = (
    w3.eth.block_number
    if TO_BLOCK_RAW.lower() == "latest"
    else int(TO_BLOCK_RAW)
)

event_names = [
    "AuctionCreated",
    "AuctionSuccessful",
    "AuctionCancelled",
    "Pause",
    "Unpause",
]

rows = []
block_cache = {}

# Alchemy Free autorise une plage maximale de 10 blocs
CHUNK_SIZE = 10

for start_block in range(FROM_BLOCK, to_block + 1, CHUNK_SIZE):
    end_block = min(start_block + CHUNK_SIZE - 1, to_block)

    print(f"Lecture des blocs {start_block} à {end_block}")

    for event_name in event_names:
        event_class = getattr(contract.events, event_name)

        try:
            logs = event_class().get_logs(
                from_block=start_block,
                to_block=end_block
            )
        except Exception as exc:
            print(f"Erreur {event_name}, blocs {start_block}-{end_block}: {exc}")
            continue

        for item in logs:
            block_number = item["blockNumber"]

            if block_number not in block_cache:
                block_cache[block_number] = w3.eth.get_block(block_number)

            block = block_cache[block_number]
            args = dict(item["args"])
            token_id = args.get("tokenId")
            tx = w3.eth.get_transaction(item["transactionHash"])

            rows.append({
                "case_id": str(token_id) if token_id is not None else "GLOBAL",
                "activity": event_name,
                "timestamp": pd.to_datetime(
                    block["timestamp"], unit="s", utc=True
                ),
                "resource": tx["from"],
                "transaction_id": item["transactionHash"].hex(),
                "block_number": block_number,
                "log_index": item["logIndex"],
                "details": json.dumps(
                    {k: str(v) for k, v in args.items()}
                )
            })

columns = [
    "case_id", "activity", "timestamp", "resource",
    "transaction_id", "block_number", "log_index", "details"
]

df = pd.DataFrame(rows, columns=columns)

if not df.empty:
    df = df.sort_values(
        ["timestamp", "block_number", "log_index"]
    )

df.to_csv("auction_logs.csv", index=False, encoding="utf-8-sig")
print(f"CSV créé : auction_logs.csv ({len(df)} événements)")

# Convertir le CSV en journal de processus XES
log = EventLog()

if not df.empty:
    for case_id, group in df.groupby("case_id", sort=False):
        trace = Trace()
        trace.attributes["concept:name"] = str(case_id)

        for _, row in group.iterrows():
            trace.append(Event({
                "concept:name": str(row["activity"]),
                "time:timestamp": row["timestamp"].to_pydatetime(),
                "org:resource": str(row["resource"]),
                "transaction_id": str(row["transaction_id"]),
                "block_number": int(row["block_number"]),
            }))

        log.append(trace)

xes_exporter.apply(log, "auction_logs.xes")
print(f"XES créé : auction_logs.xes ({len(log)} traces)")