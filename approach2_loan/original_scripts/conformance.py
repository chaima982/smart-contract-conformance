from pathlib import Path
import pandas as pd
import pm4py

BASE_DIR = Path(__file__).resolve().parent
CSV_FILE = BASE_DIR / "event_log.csv"
BPMN_FILE = BASE_DIR / "demo_running_example.bpmn"
RESULTS_FILE = BASE_DIR / "conformance_results.csv"
SUMMARY_FILE = BASE_DIR / "conformance_summary.csv"
FITNESS_THRESHOLD = 0.999999

print("\n" + "=" * 72)
print("          CONFORMANCE CHECKING: SOLIDITY EVENT LOG / BPMN")
print("=" * 72)

if not CSV_FILE.exists():
    raise FileNotFoundError(
        f"Event log not found: {CSV_FILE}\nRun this first: node extract.js"
    )
if not BPMN_FILE.exists():
    raise FileNotFoundError(
        f"BPMN model not found: {BPMN_FILE}\n"
        "Place demo_running_example.bpmn in the same folder."
    )

df = pd.read_csv(CSV_FILE)
df.columns = df.columns.str.strip()

required = ["Case ID", "Event ID", "Activity", "Timestamp"]
missing = [column for column in required if column not in df.columns]
if missing:
    raise ValueError(f"Missing columns in the CSV: {missing}")

df = df.dropna(subset=["Case ID", "Activity", "Timestamp"]).copy()
df["Case ID"] = df["Case ID"].astype(str).str.strip()
df["Activity"] = df["Activity"].astype(str).str.strip()
df["Timestamp"] = pd.to_datetime(df["Timestamp"], errors="coerce", utc=True)
df = df.dropna(subset=["Timestamp"])

if df.empty:
    raise ValueError("No usable events found in event_log.csv.")

df["Event ID"] = pd.to_numeric(df["Event ID"], errors="coerce")
df = df.sort_values(
    ["Case ID", "Timestamp", "Event ID"],
    kind="stable"
)
df["Timestamp"] = df["Timestamp"] + pd.to_timedelta(df.groupby("Case ID").cumcount(), unit="ms")
formatted = pm4py.format_dataframe(
    df,
    case_id="Case ID",
    activity_key="Activity",
    timestamp_key="Timestamp"
)
event_log = pm4py.convert_to_event_log(formatted)

bpmn = pm4py.read_bpmn(str(BPMN_FILE))
net, initial_marking, final_marking = pm4py.convert_to_petri_net(bpmn)

model_activities = {
    transition.label for transition in net.transitions
    if transition.label is not None
}
log_activities = set(formatted["concept:name"].dropna().unique())
unknown_activities = sorted(log_activities - model_activities)

print(f"Event log            : {CSV_FILE.name}")
print(f"BPMN model           : {BPMN_FILE.name}")
print(f"Number of events     : {len(formatted)}")
print(f"Number of traces     : {len(event_log)}")
print(f"Log activities       : {len(log_activities)}")
print(f"Model activities     : {len(model_activities)}")

if unknown_activities:
    print("\nLog activities missing from model tasks:")
    for activity in unknown_activities:
        print(f"  - {activity}")

# Fitness and precision are separate metrics; neither is forced to 1.
fitness_info = pm4py.fitness_alignments(
    event_log, net, initial_marking, final_marking
)
precision_info = pm4py.precision_alignments(
    event_log, net, initial_marking, final_marking
)
alignments = pm4py.conformance_diagnostics_alignments(
    event_log, net, initial_marking, final_marking
)

def get_number(mapping, *keys):
    if not isinstance(mapping, dict):
        return None
    for key in keys:
        value = mapping.get(key)
        if value is not None:
            try:
                return float(value)
            except (TypeError, ValueError):
                pass
    return None

average_fitness = get_number(fitness_info, "average_trace_fitness")
log_fitness = get_number(fitness_info, "log_fitness")
fitting_raw = get_number(
    fitness_info, "percentage_of_fitting_traces", "percFitTraces"
)
precision = get_number(precision_info, "precision")
# PM4Py versions may expose fitting percentage as either 0..1 or 0..100.
if fitting_raw is None:
    pm4py_fitting_percent = None
elif fitting_raw <= 1:
    pm4py_fitting_percent = fitting_raw * 100
else:
    pm4py_fitting_percent = fitting_raw

trace_details = []
for index, (trace, alignment) in enumerate(zip(event_log, alignments), start=1):
    trace_fitness = alignment.get("fitness")
    try:
        trace_fitness = float(trace_fitness) if trace_fitness is not None else None
    except (TypeError, ValueError):
        trace_fitness = None

    conformant = (
        trace_fitness is not None and trace_fitness >= FITNESS_THRESHOLD
    )
    trace_details.append({
        "Trace": index,
        "Case ID": trace.attributes.get("concept:name", f"trace_{index}"),
        "Cost": alignment.get("cost"),
        "Fitness": trace_fitness,
        "Strict conformance": "CONFORMANT" if conformant else "NON-CONFORMANT"
    })

results_df = pd.DataFrame(trace_details)
total = len(trace_details)
conforming = sum(
    row["Strict conformance"] == "CONFORMANT" for row in trace_details
)
nonconforming = total - conforming
strict_rate = (100 * conforming / total) if total else 0.0

def metric_line(label, value):
    if value is None:
        print(f"{label:<34}: unavailable")
    else:
        print(f"{label:<34}: {value:.4f} ({value * 100:.2f} %)")

print("\n" + "=" * 72)
print("                         OVERALL RESULTS")
print("=" * 72)
metric_line("Average trace fitness", average_fitness)
metric_line("Overall log fitness", log_fitness)
metric_line("Model precision", precision)
if pm4py_fitting_percent is not None:
    print(f"{'Fitting traces (PM4Py)':<34}: {pm4py_fitting_percent:.2f} %")
print("-" * 72)
print(f"{'Total traces':<34}: {total}")
print(f"{'Strictly conformant traces':<34}: {conforming}")
print(f"{'Non-conformant traces':<34}: {nonconforming}")
print(f"{'Strict conformance rate':<34}: {strict_rate:.2f} %")
print("-" * 72)

if total and conforming == total:
    print("DECISION: all traces are conformant.")
elif conforming:
    print("DECISION: partial conformance.")
else:
    print("DECISION: no fully conformant traces.")

print("\n" + "=" * 72)
print("                    TRACE-BY-TRACE DIAGNOSTICS")
print("=" * 72)
if not results_df.empty:
    display = results_df.copy()
    display["Fitness"] = display["Fitness"].map(
        lambda value: f"{value:.4f}" if pd.notna(value) else "N/D"
    )
    print(display.to_string(index=False))

results_df.to_csv(RESULTS_FILE, index=False, encoding="utf-8-sig")
summary_df = pd.DataFrame([{
    "Total traces": total,
    "Conformant traces": conforming,
    "Non-conformant traces": nonconforming,
    "Strict conformance rate (%)": round(strict_rate, 2),
    "Average trace fitness": average_fitness,
    "Overall log fitness": log_fitness,
    "Model precision": precision,
    "Fitting traces PM4Py (%)": pm4py_fitting_percent,
    "Conformance threshold": FITNESS_THRESHOLD,
    "Unknown activities": "; ".join(unknown_activities)
}])
summary_df.to_csv(SUMMARY_FILE, index=False, encoding="utf-8-sig")

print("\nReports exported:")
print(f"  - {RESULTS_FILE.name}")
print(f"  - {SUMMARY_FILE.name}")
print("=" * 72)
