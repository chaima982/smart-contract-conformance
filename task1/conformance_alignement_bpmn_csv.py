#!/usr/bin/env python3
"""
conformance_bpmn_csv.py - Conformance checking par alignements : modèle BPMN (.bpmn) vs journal CSV.

Usage :
    python conformance_bpmn_csv.py MonContrat.bpmn journal.csv
    python conformance_bpmn_csv.py MonContrat.bpmn journal.csv --events Transfer,Approval
    python conformance_bpmn_csv.py MonContrat.bpmn journal.csv --case punk_index
    python conformance_bpmn_csv.py MonContrat.bpmn journal.csv --no-loop --out resultats
"""
import argparse
import re
import sys
from pathlib import Path

import pandas as pd
import pm4py
from pm4py.objects.petri_net.obj import Marking, PetriNet
from pm4py.objects.petri_net.utils import petri_utils

ALIASES = {}                     # nom du modèle -> nom du journal, ex. {"Pause": "Paused"}
IGNORED = {"Fin", "Revert", "for", "while", "if"}     # libellés BPMN qui ne sont pas des activités
AUTO_PATTERN = re.compile(r"^(?:\[[^\]]*\]\s*)?([A-Za-z_]\w*)\s*(?:\(|\u2014|$)")


# ------------------------------------------------------------------ modèle BPMN
def activity_of(label, events):
    if not label:
        return None
    text = label.strip()
    if events:
        for name in events:
            pattern = r"^(?:\[[^\]]*\]\s*)?" + re.escape(name) + r"\s*(?:\(|\u2014|$)"
            if re.match(pattern, text):
                return ALIASES.get(name, name)
        return None
    match = AUTO_PATTERN.match(text)
    if match and match.group(1) not in IGNORED:
        return ALIASES.get(match.group(1), match.group(1))
    return None


def start_and_end(net, im, fm):
    start = next(iter(im)) if im else next((p for p in net.places if not p.in_arcs), None)
    end = next(iter(fm)) if fm else next((p for p in net.places if not p.out_arcs), None)
    if start is None or end is None:
        sys.exit("Could not find the model's start or end place.")
    return start, end


def load_net(bpmn_path, events, loop):
    bpmn = pm4py.read_bpmn(str(bpmn_path))
    net, im, fm = pm4py.convert_to_petri_net(bpmn)     
    start, end = start_and_end(net, im, fm)
    if not im:
        im = Marking({start: 1})
    if not fm:
        fm = Marking({end: 1})
    if len(fm) != 1:
        print(f"Warning: {len(fm)} final places in the final marking.")
    for transition in net.transitions:
        transition.label = activity_of(transition.label, events)
    if loop:
        back = PetriNet.Transition("loop_back", None)  # silencieuse
        net.transitions.add(back)
        petri_utils.add_arc_from_to(end, back, net)
        petri_utils.add_arc_from_to(back, start, net)
    return net, im, fm


# ------------------------------------------------------------------ journal CSV
def load_csv(path, case_col, act_col, time_col, order_cols, sep):
    df = pd.read_csv(path, sep=sep, encoding="utf-8-sig")
    for col in (case_col, act_col, time_col):
        if col not in df.columns:
            sys.exit(f"Column '{col}' is missing from the CSV. Available columns: {list(df.columns)}")
    if df.empty:
        sys.exit("The CSV event log is empty.")
    df[time_col] = pd.to_datetime(df[time_col], utc=True, errors="coerce")
    if df[time_col].isna().any():
        print(f"Warning: ignoring {int(df[time_col].isna().sum())} unreadable timestamp(s).")
        df = df.dropna(subset=[time_col])
    keys = [c for c in order_cols if c in df.columns] or [time_col]
    df = df.sort_values([case_col] + keys, kind="stable")
    df = df.rename(columns={case_col: "case:concept:name",
                            act_col: "concept:name",
                            time_col: "time:timestamp"})
    df["case:concept:name"] = df["case:concept:name"].astype(str)
    df["concept:name"] = df["concept:name"].astype(str)
    return pm4py.convert_to_event_log(df)


def check_exists(path, kind):
    if not Path(path).exists():
        sys.exit(f"{kind} file not found: {path}")


# ------------------------------------------------------------------ rapport
def pct(x):
    return "n/a" if x is None else f"{100 * x:.1f} %"


def verdict(value, good=0.95, medium=0.80):
    if value is None:
        return "n/a"
    return "Very good" if value >= good else "Moderate" if value >= medium else "Low"


def count_moves(alignment):
    log_moves, model_moves = [], []
    for log_label, model_label in alignment:
        if log_label != ">>" and model_label == ">>":
            log_moves.append(log_label)          # événement interdit par le modèle
        elif log_label == ">>" and model_label not in (">>", None):
            model_moves.append(model_label)      # étape attendue mais absente
    return log_moves, model_moves


def safe_precision(log, net, im, fm):
    try:
        return pm4py.precision_alignments(log, net, im, fm)
    except Exception as error:
        print(f"Precision could not be calculated: {error}")
        return None


def show_report(log, net, im, fm, out_dir):
    fit = pm4py.fitness_alignments(log, net, im, fm)
    precision = safe_precision(log, net, im, fm)
    diagnostics = pm4py.conformance_diagnostics_alignments(log, net, im, fm)

    rows, all_log_moves, all_model_moves = [], [], []
    for index, (trace, d) in enumerate(zip(log, diagnostics)):
        log_moves, model_moves = count_moves(d["alignment"])
        all_log_moves += log_moves
        all_model_moves += model_moves
        reasons = []
        if log_moves:
            reasons.append(f"not allowed by the model: {', '.join(sorted(set(log_moves)))}")
        if model_moves:
            reasons.append(f"expected but missing: {', '.join(sorted(set(model_moves)))}")
        rows.append({
            "case_id": trace.attributes.get("concept:name", str(index)),
            "event_count": len(trace),
            "fitness_%": round(100 * d["fitness"], 1),
            "log_deviations": len(log_moves),
            "model_deviations": len(model_moves),
            "conformant": not log_moves and not model_moves,
            "reason": "; ".join(reasons) or "conformant",
        })
    per_trace = pd.DataFrame(rows)

    n = len(per_trace)
    conform_rate = per_trace["conformant"].mean()
    avg_fitness = fit["average_trace_fitness"]
    log_fitness = fit["log_fitness"]
    f_measure = (2 * log_fitness * precision / (log_fitness + precision)
                 if precision is not None and (log_fitness + precision) > 0 else None)

    line = "=" * 78
    bad = per_trace[~per_trace["conformant"]]
    print(f"\n{line}\n VERDICT\n{line}")
    if bad.empty:
        print(f"  CONFORMANT: All {n} event-log traces conform to the BPMN model.")
    else:
        print(f"  NON-CONFORMANT: {len(bad)} of {n} traces ({pct(len(bad) / n)}) "
              "deviate from the BPMN model.")
        print(f"  The other {n - len(bad)} ({pct(conform_rate)}) traces conform.")
    print("  BPMN model = expected behavior; CSV log = observed behavior.")

    print(f"\n{line}\n METRIC DETAILS ({n} traces)\n{line}")
    summary = pd.DataFrame([
        ["Trace conformance (perfect traces)", pct(conform_rate),
         f"{int(per_trace['conformant'].sum())} of {n} traces without deviations", verdict(conform_rate)],
        ["Average trace fitness", pct(avg_fitness), "Mean fitness across traces", verdict(avg_fitness)],
        ["Overall log fitness", pct(log_fitness),
         "Share of the log replayed by the model", verdict(log_fitness)],
        ["Precision", pct(precision),
         "Share of model behavior observed in the log", verdict(precision, 0.8, 0.5)],
        ["F-measure", pct(f_measure), "Harmonic mean of fitness and precision", verdict(f_measure, 0.8, 0.5)],
    ], columns=["Metric", "Value", "Interpretation", "Assessment"])
    print(summary.to_string(index=False))

    print(f"\n{line}\n NON-CONFORMANT TRACES (WORST 10)\n{line}")
    if bad.empty:
        print("  none")
    else:
        worst = bad.sort_values(["fitness_%", "event_count"], ascending=[True, False]).head(10)
        print(worst[["case_id", "event_count", "fitness_%", "reason"]].to_string(index=False))

    print(f"\n{line}\n MOST FREQUENT DEVIATIONS\n{line}")
    for title, moves in (("Log events NOT ALLOWED by the model", all_log_moves),
                         ("Model steps EXPECTED but missing from the log", all_model_moves)):
        print(f"\n{title}:")
        if moves:
            counts = (pd.Series(moves).value_counts().head(10)
                      .rename_axis("activity").reset_index(name="occurrences"))
            print(counts.to_string(index=False))
        else:
            print("  none")

    out_dir.mkdir(parents=True, exist_ok=True)
    per_trace.to_csv(out_dir / "alignment_results.csv", index=False)
    summary.to_csv(out_dir / "alignment_summary.csv", index=False)
    print(f"\nFiles written to: {out_dir.resolve()}")


# ------------------------------------------------------------------ programme principal
def main():
    p = argparse.ArgumentParser(description="Conformance checking: BPMN model vs CSV event log (alignments)")
    p.add_argument("bpmn", help="reference model (.bpmn)")
    p.add_argument("csv", help="event log (.csv)")
    p.add_argument("--case", default="case_id", help="case identifier column")
    p.add_argument("--activity", default="activity", help="activity column")
    p.add_argument("--timestamp", default="timestamp", help="timestamp column")
    p.add_argument("--order", default="block,log_index", help="columns defining event order")
    p.add_argument("--sep", default=",")
    p.add_argument("--no-loop", action="store_true", help="do not connect the end of the model back to its start")
    p.add_argument("--events", default="", help="visible activities, comma-separated")
    p.add_argument("--out", default=".")
    a = p.parse_args()

    check_exists(a.bpmn, "BPMN")
    check_exists(a.csv, "CSV")
    events = [e.strip() for e in a.events.split(",") if e.strip()]
    order_cols = [c.strip() for c in a.order.split(",") if c.strip()]

    net, im, fm = load_net(a.bpmn, events, loop=not a.no_loop)
    log = load_csv(a.csv, a.case, a.activity, a.timestamp, order_cols, a.sep)

    model_labels = {t.label for t in net.transitions if t.label}
    log_labels = {e["concept:name"] for trace in log for e in trace}
    common = model_labels & log_labels
    print(f"Activities shared by model and log ({len(common)}): {sorted(common)}")
    print(f"Log activities absent from model: {sorted(log_labels - model_labels) or 'none'}")
    print(f"Model activities absent from log: {sorted(model_labels - log_labels) or 'none'}")
    if not common:
        sys.exit("\nNo shared activities: fitness will be 0%. "
                 "Check activity names (use --events or the ALIASES dictionary).")

    show_report(log, net, im, fm, Path(a.out))


if __name__ == "__main__":
    main()