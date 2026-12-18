
import argparse
import re
import sys
from pathlib import Path

import pandas as pd
import pm4py
from pm4py.objects.petri_net.obj import Marking, PetriNet
from pm4py.objects.petri_net.utils import petri_utils

# Renommage éventuel : nom trouvé dans le modèle -> nom utilisé dans le journal.
# Exemple : {"Pause": "Paused"}
ALIASES = {}

# Détection automatique d'une émission d'événement :
# « [fonction] NomEvenement(args) »  ou  « NomEvenement(args) »
EMIT_PATTERN = re.compile(r"^(?:\[[^\]]*\]\s*)?([A-Z][A-Za-z0-9_]*)\s*\(")


# ---------------------------------------------------------------------------
# Modèle
# ---------------------------------------------------------------------------
def activity_of(label, events):
    """Retourne le nom d'activité d'une transition, ou None (transition silencieuse)."""
    if not label:
        return None
    text = label.strip()
    if events:
        for name in events:
            pattern = r"^(?:\[[^\]]*\]\s*)?" + re.escape(name) + r"\s*\("
            if re.match(pattern, text):
                return ALIASES.get(name, name)
        return None
    match = EMIT_PATTERN.match(text)
    if match:
        return ALIASES.get(match.group(1), match.group(1))
    return None


def start_and_end(net, im, fm):
    """Place de départ et d'arrivée : marquages du PNML, sinon places sans entrée / sans sortie."""
    start = next(iter(im)) if im else next((p for p in net.places if not p.in_arcs), None)
    end = next(iter(fm)) if fm else next((p for p in net.places if not p.out_arcs), None)
    if start is None or end is None:
        sys.exit("Could not find the model's start or end place.")
    return start, end


def load_net(pnml_path, events, loop):
    net, im, fm = pm4py.read_pnml(pnml_path)
    start, end = start_and_end(net, im, fm)
    if not im:
        im = Marking({start: 1})
    if not fm:
        fm = Marking({end: 1})

    for transition in net.transitions:
        transition.label = activity_of(transition.label, events)

    if loop:
        # Permet d'enchaîner plusieurs appels dans une même trace (créer puis vendre, etc.).
        back = PetriNet.Transition("loop_back", None)  # silencieuse
        net.transitions.add(back)
        petri_utils.add_arc_from_to(end, back, net)
        petri_utils.add_arc_from_to(back, start, net)
    return net, im, fm


# ---------------------------------------------------------------------------
# Journal
# ---------------------------------------------------------------------------
def load_xes(path):
    log = pm4py.read_xes(str(path))
    log = pm4py.convert_to_event_log(log)
    if len(log) == 0:
        sys.exit("The XES event log is empty.")
    return log


def check_exists(path):
    if not Path(path).exists():
        here = sorted(str(p) for p in Path(".").rglob("*")
                      if p.suffix.lower() in (".pnml", ".xes"))[:15]
        sys.exit(f"File not found: {path}\nFound .pnml/.xes files: {here}")


# ---------------------------------------------------------------------------
# Rapport
# ---------------------------------------------------------------------------
def pct(x):
    return "n/a" if x is None else f"{100 * x:.1f} %"


def verdict(value, good=0.95, medium=0.80):
    if value is None:
        return "n/a"
    return "Very good" if value >= good else "Moderate" if value >= medium else "Low"


def count_moves(alignment):
    """Déviations d'un alignement.
    - déplacement sur le log    : événement réel que le modèle n'autorise pas ;
    - déplacement sur le modèle : étape visible attendue par le modèle mais absente du log."""
    log_moves, model_moves = [], []
    for log_label, model_label in alignment:
        if log_label != ">>" and model_label == ">>":
            log_moves.append(log_label)
        elif log_label == ">>" and model_label not in (">>", None):
            model_moves.append(model_label)
    return log_moves, model_moves


def safe_precision(log, net, im, fm):
    try:
        return pm4py.precision_alignments(log, net, im, fm)
    except Exception as error:  # la précision peut échouer sur des modèles complexes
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
    if precision is not None and (log_fitness + precision) > 0:
        f_measure = 2 * log_fitness * precision / (log_fitness + precision)
    else:
        f_measure = None

    line = "=" * 78
    bad = per_trace[~per_trace["conformant"]]
    print(f"\n{line}\n VERDICT\n{line}")
    if bad.empty:
        print(f"  CONFORMANT: All {n} event-log traces conform to the PNML model.")
    else:
        print(f"  NON-CONFORMANT: {len(bad)} of {n} traces ({pct(len(bad) / n)}) deviate from the PNML model.")
        print(f"  The other {n - len(bad)} ({pct(conform_rate)}) traces conform.")
    print("  PNML model = expected behavior; XES log = observed behavior.")

    print(f"\n{line}\n METRIC DETAILS ({n} traces)\n{line}")
    summary = pd.DataFrame([
        ["Trace conformance (perfect traces)", pct(conform_rate),
         f"{int(per_trace['conformant'].sum())} of {n} traces without any deviations",
         verdict(conform_rate)],
        ["Average trace fitness", pct(avg_fitness),
         "Mean fitness across traces", verdict(avg_fitness)],
        ["Overall log fitness", pct(log_fitness),
         "Share of the log replayed by the model", verdict(log_fitness)],
        ["Precision", pct(precision),
         "Share of model behavior observed in the log", verdict(precision, 0.8, 0.5)],
        ["F-measure (fitness + precision)", pct(f_measure),
         "Harmonic mean of fitness and precision", verdict(f_measure, 0.8, 0.5)],
    ], columns=["Metric", "Value", "Interpretation", "Assessment"])
    print(summary.to_string(index=False))

    print(f"""
HOW TO READ THESE METRICS
- Fitness: Does the model allow everything that actually happened?
    100% = every event in the log is allowed by the model.
    Low fitness = the log contains behavior that is not allowed by the model.
- Precision: Does the model allow MUCH MORE behavior than what was observed?
    Low precision = the model is too permissive (it accepts almost any sequence).
- Trace conformance: percentage of traces without any deviations.""")

    print(f"\n{line}\n NON-CONFORMANT TRACES (WORST 10)\n{line}")
    if bad.empty:
        print("  none")
    else:
        worst = bad.sort_values(["fitness_%", "event_count"], ascending=[True, False]).head(10)
        print(worst[["case_id", "event_count", "fitness_%", "reason"]].to_string(index=False))

    print(f"\n{line}\n MOST FREQUENT DEVIATIONS\n{line}")
    for title, moves in (
        ("Log events NOT ALLOWED by the model", all_log_moves),
        ("Model steps EXPECTED but missing from the log", all_model_moves),
    ):
        print(f"\n{title}:")
        if moves:
            counts = (pd.Series(moves).value_counts().head(10)
                      .rename_axis("activity").reset_index(name="occurrences"))
            print(counts.to_string(index=False))
        else:
            print("  none")

    out_dir.mkdir(parents=True, exist_ok=True)
    results_file = out_dir / "alignment_results.csv"
    summary_file = out_dir / "alignment_summary.csv"
    per_trace.to_csv(results_file, index=False)
    summary.to_csv(summary_file, index=False)
    print(f"\nFiles written: {results_file.resolve()}\n              {summary_file.resolve()}")


# ---------------------------------------------------------------------------
# Programme principal
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Conformance checking: PNML model vs XES event log")
    parser.add_argument("pnml", help="reference model (.pnml)")
    parser.add_argument("xes", help="event log (.xes)")
    parser.add_argument("--no-loop", action="store_true",
                        help="do not connect the end of the model back to its start")
    parser.add_argument("--events", default="",
                        help="events to make visible in the model, comma-separated "
                             "(default: automatic detection)")
    parser.add_argument("--out", default=".", help="output directory for CSV files")
    args = parser.parse_args()

    check_exists(args.pnml)
    check_exists(args.xes)
    events = [e.strip() for e in args.events.split(",") if e.strip()]

    net, im, fm = load_net(args.pnml, events, loop=not args.no_loop)
    log = load_xes(args.xes)

    model_labels = {t.label for t in net.transitions if t.label}
    log_labels = {e["concept:name"] for trace in log for e in trace}
    common = model_labels & log_labels
    print(f"Visible model transitions: {sum(1 for t in net.transitions if t.label)}")
    print(f"End-to-start loop: {'no' if args.no_loop else 'yes'}")
    print(f"Activities shared by model and log ({len(common)}): {sorted(common)}")
    print(f"Log activities absent from model: {sorted(log_labels - model_labels) or 'none'}")
    print(f"Model activities absent from log: {sorted(model_labels - log_labels) or 'none'}")
    if not common:
        sys.exit("\nNo shared activities: fitness will necessarily be 0%. "
                 "Check activity names (use --events or the ALIASES dictionary).")

    show_report(log, net, im, fm, Path(args.out))


if __name__ == "__main__":
    main()