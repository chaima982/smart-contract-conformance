"""Reproduces the Approach-1 figures reported in the thesis (Section 4.3.6 and Table tab-val-faults-a1):
permissive (code-derived) model vs hand-written state rule, shuffle test (seeds 42-51),
empty-trace check, and fault injection F1-F4 with two declarative rules.
Reads data/auction_logs_long.csv and data/contract.bpmn; writes results/thesis_results.json and
results/fault_injection_results.csv. No network needed.
Run (PM4Py 2.7.23.15):  python approach1_auction/thesis_figures.py"""
import os, sys, json, random, statistics, warnings
warnings.filterwarnings("ignore"); os.environ.setdefault("TQDM_DISABLE", "1")
import pandas as pd, pm4py
from pm4py.objects.petri_net.obj import PetriNet, Marking
from pm4py.objects.petri_net.utils import petri_utils
from pm4py.objects.log.obj import Trace
from pm4py.algo.conformance.alignments.petri_net import algorithm as ali_algo

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import conformance_alignement_bpmn_csv as C   # unchanged copy of the original alignment script
DATA, RESULTS = os.path.join(HERE, "data"), os.path.join(HERE, "results")
LOG_CSV = os.path.join(DATA, "auction_logs_long.csv")
SEEDS = range(42, 52)
CREATE, ENDS = "AuctionCreated", ("AuctionSuccessful", "AuctionCancelled")

def permissive_model():
    """Model derived from the code by Sol2bpmn, with the silent end->start loop (as in the thesis)."""
    return C.load_net(os.path.join(DATA, "contract.bpmn"), [], loop=True)

def state_rule_model():
    """Hand-written state rule: a sale or a cancellation needs an open creation of the same token.
    idle -AuctionCreated-> on_sale -(AuctionSuccessful|AuctionCancelled)-> idle, plus a silent
    'window_end' on_sale -> idle for auctions still open when the block window ends."""
    net = PetriNet("state_rule"); idle, sale = PetriNet.Place("idle"), PetriNet.Place("on_sale")
    net.places.update({idle, sale})
    def T(n, l, s, d):
        t = PetriNet.Transition(n, l); net.transitions.add(t)
        petri_utils.add_arc_from_to(s, t, net); petri_utils.add_arc_from_to(t, d, net)
    T("created", CREATE, idle, sale); T("successful", ENDS[0], sale, idle)
    T("cancelled", ENDS[1], sale, idle); T("window_end", None, sale, idle)
    for p in (idle, sale):                      # Pause/Unpause allowed in both states
        T(f"pause_{p.name}", "Pause", p, p); T(f"unpause_{p.name}", "Unpause", p, p)
    return net, Marking({idle: 1}), Marking({idle: 1})

def traces_from_csv():
    df = pd.read_csv(LOG_CSV, encoding="utf-8-sig", dtype={"case_id": str})
    df = df.sort_values(["case_id", "block_number", "log_index"], kind="stable")
    return {c: g["activity"].tolist() for c, g in df.groupby("case_id", sort=True)}, len(df)

def to_log(traces):
    rows = [{"case:concept:name": c, "concept:name": a, "time:timestamp": pd.Timestamp(1_500_000_000 + i, unit="s", tz="UTC")}
            for c, acts in traces.items() for i, a in enumerate(acts)]
    return pm4py.convert_to_event_log(pd.DataFrame(rows))

def evaluate(traces, model, precision=True):
    log = to_log(traces); net, im, fm = model
    diag = pm4py.conformance_diagnostics_alignments(log, net, im, fm)
    fit = pm4py.fitness_alignments(log, net, im, fm)
    fitting = sum(1 for d in diag if d["fitness"] >= 0.999999)
    res = {"traces": len(log), "fitting": fitting, "avg_trace_fitness": round(float(fit["average_trace_fitness"]), 4),
           "log_fitness": round(float(fit["log_fitness"]), 4)}
    if precision:
        p = float(pm4py.precision_alignments(log, net, im, fm)); lf = float(fit["log_fitness"])
        res.update(precision=round(p, 4), F=round(2 * lf * p / (lf + p), 4))
    return res, diag

def rules_violated(acts):
    """Two declarative rules: (1) an end event needs an open creation of the same token;
    (2) no second creation while an auction of the token is open."""
    open_ = False
    for a in acts:
        if a == CREATE:
            if open_: return True
            open_ = True
        elif a in ENDS:
            if not open_: return True
            open_ = False
    return False

def faults(acts):
    i = acts.index(CREATE); e = next(j for j in range(i + 1, len(acts)) if acts[j] in ENDS)
    f1 = acts[:i] + [acts[e]] + acts[i:e] + acts[e + 1:]          # sale/cancel moved before the creation
    f2 = acts[:i] + acts[i + 1:]                                     # creation removed
    f3 = acts[:i + 1] + [CREATE] + acts[i + 1:]                      # creation duplicated
    f4 = acts[:e + 1] + [acts[e]] + acts[e + 1:]                     # end event duplicated
    return {"F1 sale/cancel before creation (swap)": f1, "F2 creation removed": f2,
            "F3 creation duplicated": f3, "F4 end event duplicated": f4}

def main():
    traces, n_events = traces_from_csv()
    multi = {c: a for c, a in traces.items() if len(a) >= 2}
    trunc = {c: a for c, a in traces.items() if a[0] != CREATE}
    keep = {c: a for c, a in traces.items() if a[0] == CREATE}
    P, S = permissive_model(), state_rule_model()
    out = {"csv": os.path.basename(LOG_CSV), "pm4py": pm4py.__version__, "traces": len(traces),
           "multi_event_traces": len(multi), "events": n_events, "left_truncated_traces": len(trunc), "results": {}}
    R = out["results"]
    for name, m in (("permissive", P), ("state_rule", S)):
        for sub, tr in (("all", traces), ("multi", multi), ("without_left_truncated", keep)):
            R[f"{name}/{sub}"] = evaluate(tr, m)[0]
    for name, m in (("permissive", P), ("state_rule", S)):
        vals = []
        for seed in SEEDS:
            rng = random.Random(seed); sh = {}
            for c, a in multi.items():
                a = a[:]; rng.shuffle(a); sh[c] = a
            vals.append(evaluate(sh, m, precision=False)[0]["avg_trace_fitness"])
        R[f"{name}/multi_shuffled"] = {"seeds": "42-51", "mean_avg_trace_fitness": round(statistics.mean(vals), 4),
                                       "std": round(statistics.pstdev(vals), 4)}
    a = ali_algo.apply(Trace(), *P)
    R["empty_trace_on_permissive"] = {"cost": a["cost"], "visible_steps": sum(1 for _, x in a["alignment"] if x not in (None, ">>"))}
    # fault injection on the multi-event traces that fit the state rule (clean traces)
    _, diag = evaluate(multi, S, precision=False)
    clean = {c: acts for (c, acts), d in zip(multi.items(), diag) if d["fitness"] >= 0.999999 and CREATE in acts
             and any(x in ENDS for x in acts[acts.index(CREATE):])}
    rows = []
    variants = {"clean": clean}
    for c, acts in clean.items():
        for k, v in faults(acts).items(): variants.setdefault(k, {})[c] = v
    for k, tr in variants.items():
        rp, dp = evaluate(tr, P, precision=False); rs, ds = evaluate(tr, S, precision=False)
        rows.append({"fault": k, "traces": len(tr),
                     "permissive_flagged": sum(d["fitness"] < 0.999999 for d in dp), "permissive_avg_fitness": rp["avg_trace_fitness"],
                     "state_rule_flagged": sum(d["fitness"] < 0.999999 for d in ds), "state_rule_avg_fitness": rs["avg_trace_fitness"],
                     "rules_flagged": sum(rules_violated(a) for a in tr.values())})
    out["fault_injection"] = rows
    json.dump(out, open(os.path.join(RESULTS, "thesis_results.json"), "w"), indent=1)
    pd.DataFrame(rows).to_csv(os.path.join(RESULTS, "fault_injection_results.csv"), index=False)
    print(json.dumps(out, indent=1))

if __name__ == "__main__":
    main()
