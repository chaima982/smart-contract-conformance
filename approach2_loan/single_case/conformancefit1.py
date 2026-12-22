
import os
import pandas as pd
import pm4py

from pm4py.objects.conversion.log import converter as log_converter
from pm4py.algo.conformance.alignments.petri_net import algorithm as alignments


# ============================================================
# CONFIGURATION
# ============================================================

CSV_FILE = "event_log.csv"
BPMN_FILE = "demo_running_example.bpmn"
OUTPUT_DIR = "conformance_results"

os.makedirs(OUTPUT_DIR, exist_ok=True)


# ============================================================
# 1. LOAD THE CSV EVENT LOG
# ============================================================

print("\n[1] Loading the CSV event log...")

if not os.path.exists(CSV_FILE):
    raise FileNotFoundError(f"File not found: {CSV_FILE}")

df = pd.read_csv(CSV_FILE, encoding="utf-8-sig")

required_columns = {"case_id", "activity"}

missing_columns = required_columns - set(df.columns)

if missing_columns:
    raise ValueError(
        f"Missing columns in the CSV: {sorted(missing_columns)}"
    )

df = df.dropna(subset=["case_id", "activity"]).copy()

df["case_id"] = df["case_id"].astype(str).str.strip()
df["activity"] = df["activity"].astype(str).str.strip()

if "timestamp" in df.columns:
    df["timestamp"] = pd.to_datetime(
        df["timestamp"], errors="coerce", utc=True
    )

    df = df.sort_values(
        ["case_id", "timestamp"], na_position="last"
    )

print("Initial event count:", len(df))
print("Initial trace count:", df["case_id"].nunique())


# ============================================================
# 2. LOAD THE BPMN MODEL
# ============================================================

print("\n[2] Loading the BPMN model...")

if not os.path.exists(BPMN_FILE):
    raise FileNotFoundError(f"File not found: {BPMN_FILE}")

bpmn_graph = pm4py.read_bpmn(BPMN_FILE)

# Get BPMN activity names. Events, gateways, and other elements
# are not considered activities in this set.

# Identify BPMN activities by their Python class without calling get_type().

bpmn_activities = set()

for node in bpmn_graph.get_nodes():
    node_name = node.get_name()

    if not node_name:
        continue

    class_name = type(node).__name__

    # Include only BPMN tasks.
    if "Task" in class_name:
        bpmn_activities.add(node_name.strip())

print("Activities detected in the BPMN model:")

for activity in sorted(bpmn_activities):
    print(" -", activity)




# ============================================================
# 3. FILTER FOR COMMON ACTIVITIES
# ============================================================

print("\n[3] Filtering for common activities...")

# Activities observed in the event log.
log_activities = set(df["activity"].unique())

# Intersection of event-log activities and BPMN activities.
common_activities = log_activities.intersection(bpmn_activities)

# Excluded events: event-log activities absent from the BPMN model.
excluded_df = df[~df["activity"].isin(common_activities)].copy()

excluded_path = os.path.join(
    OUTPUT_DIR, "excluded_events.csv"
)
excluded_df.to_csv(
    excluded_path, index=False, encoding="utf-8-sig"
)

# Filtered event log.
filtered_df = df[df["activity"].isin(common_activities)].copy()

print("\nEvent-log activities:", sorted(log_activities))
print("Common activities:", sorted(common_activities))
print("Initial event count:", len(df))
print("Retained event count:", len(filtered_df))
print("Excluded event count:", len(excluded_df))

if not common_activities:
    raise ValueError(
        "No common activities found. "
        "Check activity names in the CSV and BPMN model."
    )

if filtered_df.empty:
    raise ValueError("The event log is empty after filtering.")

# Export the filtered event log to preserve the experiment results.
filtered_path = os.path.join(
    OUTPUT_DIR, "filtered_event_log.csv"
)
filtered_df.to_csv(
    filtered_path, index=False, encoding="utf-8-sig"
)


# ============================================================
# 4. BUILD THE PM4PY EVENT LOG
# ============================================================

print("\n[4] Building the PM4Py event log...")

if "timestamp" not in filtered_df.columns:
    # PM4Py requires timestamps to build the event log. If the CSV
    # has none, create an artificial per-trace order. These are not
    # real timestamps.
    filtered_df["_order"] = filtered_df.groupby(
        "case_id"
    ).cumcount()

    filtered_df["timestamp"] = pd.to_datetime(
        filtered_df["_order"], unit="s", utc=True
    )

filtered_df = filtered_df.rename(
    columns={
        "case_id": "case:concept:name",
        "activity": "concept:name",
        "timestamp": "time:timestamp",
    }
)

event_log = log_converter.apply(
    filtered_df,
    variant=log_converter.Variants.TO_EVENT_LOG
)

print("Trace count after filtering:", len(event_log))


# ============================================================
# 5. CONVERT THE BPMN TO A PETRI NET
# ============================================================

print("\n[5] Converting the BPMN model to a Petri net...")

net, initial_marking, final_marking = pm4py.convert_to_petri_net(
    bpmn_graph
)


# ============================================================
# 6. CALCUL DES ALIGNEMENTS
# ============================================================


# ============================================================
# 6. COMPUTE ALIGNMENTS: SYNCHRONOUS MOVES ONLY
# ============================================================

print("\n[6] Computing PM4Py alignments...")

alignment_results = alignments.apply_log(
    event_log,
    net,
    initial_marking,
    final_marking
)

details = []
fitness_values = []

for index, result in enumerate(alignment_results):
    trace = event_log[index]

    case_id = trace.attributes.get(
        "concept:name", f"trace_{index + 1}"
    )

    original_fitness = result.get("fitness")
    cost = result.get("cost")

    print("\n" + "=" * 55)
    print("TRACE:", case_id)
    print("Original PM4Py fitness:", original_fitness)
    print("Original PM4Py cost:", cost)
    print("\nRetained synchronous moves:")

    alignment = result.get("alignment", [])
    synchronous_count = 0

    for move in alignment:
        log_move, model_move = move

        # A synchronous move consumes the same activity in the log
        # and in the model.
        if (
            log_move
            and model_move
            and log_move[0] != ">>"
            and model_move[0] != ">>"
            and log_move[0] == model_move[0]
        ):
            activity = log_move[0]
            synchronous_count += 1

            print("  SYNCHRONOUS:", activity)

            details.append({
                "case_id": case_id,
                "move_type": "SYNCHRONOUS",
                "log_activity": activity,
                "model_activity": activity,
                "original_fitness": original_fitness,
                "original_cost": cost
            })

    print("\nSynchronous move count:", synchronous_count)

    fitness_values.append(
        original_fitness if original_fitness is not None else 0.0
    )
for result in alignment_results:
    print("\nFULL PM4Py ALIGNMENT:")
    for move in result.get("alignment", []):
        print(repr(move))



# ============================================================
# 7. EXPORT THE RESULTS
# ============================================================

print("\n[7] Exporting the results...")

details_path = os.path.join(
    OUTPUT_DIR, "alignments_details.csv"
)

pd.DataFrame(details).to_csv(
    details_path, index=False, encoding="utf-8-sig"
)

mean_fitness = (
    sum(fitness_values) / len(fitness_values)
    if fitness_values else 0.0
)

summary_path = os.path.join(
    OUTPUT_DIR, "summary.csv"
)

pd.DataFrame([{
    "initial_events": len(df),
    "retained_events": len(filtered_df),
    "excluded_events": len(excluded_df),
    "common_activities": ", ".join(sorted(common_activities)),
    "number_of_traces": len(event_log),
    "mean_fitness": mean_fitness,
    "synchronous_moves": len(details)
}]).to_csv(
    summary_path, index=False, encoding="utf-8-sig"
)

print("\nMean original PM4Py fitness: {:.4f}".format(mean_fitness))
print("Results saved to:", OUTPUT_DIR)
print("- alignments_details.csv")
print("- summary.csv")
