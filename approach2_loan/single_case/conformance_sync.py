
import os
import pandas as pd
import pm4py

from pm4py.objects.conversion.log import converter as log_converter
from pm4py.algo.conformance.alignments.petri_net import algorithm as alignments
from pm4py.objects.conversion.bpmn import converter as bpmn_converter


# ============================================================
# CONFIGURATION
# ============================================================

CSV_FILE = "event_log.csv"
BPMN_FILE = "demo_running_example.bpmn"
OUTPUT_DIR = "conformance_results"

os.makedirs(OUTPUT_DIR, exist_ok=True)

SYNC_CSV = os.path.join(OUTPUT_DIR, "synchronous_events.csv")


# ============================================================
# 1. LOAD THE CSV
# ============================================================

print("\n[1] Loading the event log...")

df = pd.read_csv(CSV_FILE)

required = {"case_id", "activity", "timestamp"}
if not required.issubset(df.columns):
    raise ValueError(f"Required columns: {required}")

df["case_id"] = df["case_id"].astype(str).str.strip()
df["activity"] = df["activity"].astype(str).str.strip()
df["_original_index"] = range(len(df))

print("Initial event count:", len(df))


# ============================================================
# 2. PREPARE THE PM4PY EVENT LOG
# ============================================================

def make_event_log(data):
    data = data.copy()

    data["timestamp"] = pd.to_datetime(
        data["timestamp"], errors="coerce", utc=True
    )
    data = data.dropna(subset=["timestamp"])

    data = data.rename(columns={
        "case_id": "case:concept:name",
        "activity": "concept:name",
        "timestamp": "time:timestamp",
    })

    return log_converter.apply(
        data[["case:concept:name", "concept:name", "time:timestamp"]],
        variant=log_converter.Variants.TO_EVENT_LOG
    )


original_log = make_event_log(df)


# ============================================================
# 3. LOAD THE BPMN
# ============================================================

print("\n[2] Loading the BPMN model...")

bpmn_graph = pm4py.read_bpmn(BPMN_FILE)

net, initial_marking, final_marking = bpmn_converter.apply(
    bpmn_graph
)


# ============================================================
# 4. ALIGN THE ORIGINAL EVENT LOG
# ============================================================

print("\n[3] Aligning the original event log...")

initial_results = alignments.apply_log(
    original_log,
    net,
    initial_marking,
    final_marking
)


# ============================================================
# 5. EXTRACT SYNCHRONOUS EVENTS
# ============================================================

def normalize_label(move):
    if move is None:
        return None

    if isinstance(move, str):
        return move.strip() or None

    if isinstance(move, (tuple, list)):
        if not move:
            return None
        return normalize_label(move[0])

    return str(move).strip() or None


synchronous_indices = set()

# Each PM4Py trace corresponds to a case_id.
for trace_number, result in enumerate(initial_results):
    trace = original_log[trace_number]
    case_id = str(trace.attributes.get("concept:name", "")).strip()

    trace_rows = df[df["case_id"] == case_id]
    unused_indices = list(trace_rows.index)

    print(f"\nTrace: {case_id}")

    for log_move, model_move in result.get("alignment", []):
        log_label = normalize_label(log_move)
        model_label = normalize_label(model_move)

        if (
            log_label is None
            or model_label is None
            or log_label == ">>"
            or model_label == ">>"
            or log_label != model_label
        ):
            continue

        # Find a CSV occurrence that has not been used yet.
        matched_index = None

        for idx in unused_indices:
            if str(df.at[idx, "activity"]).strip() == log_label:
                matched_index = idx
                break

        if matched_index is not None:
            synchronous_indices.add(matched_index)
            unused_indices.remove(matched_index)
            print(f"  SYNCHRONOUS: {log_label}")


# ============================================================
# 6. CREATE THE EVENT LOG WITH SYNCHRONOUS EVENTS ONLY
# ============================================================

df_sync = df[
    df.index.isin(synchronous_indices)
].copy()

df_sync = df_sync.sort_values("_original_index")

print("\n[4] Filtered event log")
print("Original events:", len(df))
print("Synchronous events:", len(df_sync))

df_sync.drop(columns=["_original_index"]).to_csv(
    SYNC_CSV,
    index=False,
    encoding="utf-8-sig"
)

if df_sync.empty:
    raise ValueError(
        "No synchronous events were found. "
        "Check the activity names and case_id values."
    )

print("CSV created:", SYNC_CSV)


if len(df_sync) != 5:
    print(
        f"WARNING: found {len(df_sync)} synchronous events instead of 5. "
        "See the alignments above."
    )


# ============================================================
# 7. RECALCULATE FITNESS ON THE FILTERED EVENT LOG
# ============================================================

print("\n[5] Recalculating fitness on the filtered event log...")

filtered_log = make_event_log(df_sync.drop(
    columns=["_original_index"]
))

filtered_results = alignments.apply_log(
    filtered_log,
    net,
    initial_marking,
    final_marking
)

for i, result in enumerate(filtered_results, start=1):
    print(f"\nFiltered trace {i}")
    print("Fitness:", result.get("fitness"))
    print("Cost:", result.get("cost"))

    for log_move, model_move in result.get("alignment", []):
        print(f"  {log_move!r}  |  {model_move!r}")

print("\nProcessing complete.")
print("The displayed fitness corresponds to the filtered event log.")
