"""Exploratory analysis (NOT used for the figures of the thesis; see ../thesis_figures.py).
Compares the permissive model derived by Sol2bpmn with two strict models ('strict' and 'censoring-tolerant')
on the long SaleClockAuction log, with the shuffle test (seeds 42-51). Writes exploratory/results/.
Run:  python approach1_auction/exploratory/strict_models_analysis.py"""
import os, sys, json, random, statistics, warnings
warnings.filterwarnings("ignore")
os.environ.setdefault("TQDM_DISABLE", "1")
import pandas as pd, pm4py
from pm4py.objects.petri_net.obj import PetriNet, Marking
from pm4py.objects.petri_net.utils import petri_utils
from pm4py.objects.log.obj import EventLog, Trace
from pm4py.algo.conformance.alignments.petri_net import algorithm as ali_algo

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE); DATA = os.path.join(APP, "data")
sys.path.insert(0, APP)
import conformance_alignement_bpmn_csv as C  # unchanged copy of the original script

LOG_CSV = os.path.join(DATA, "auction_logs_long.csv")
ORDER = ["block_number", "log_index"]
SEEDS = list(range(42, 52))
OUT = os.path.join(HERE, "results")
os.makedirs(OUT, exist_ok=True)


# ------------------------------------------------------------------ models
def permissive_model():
    return C.load_net(os.path.join(DATA, "contract.bpmn"), [], loop=True)


def strict_model(censoring=False):
    """start(idle) -AuctionCreated-> on_sale -(AuctionSuccessful|AuctionCancelled)-> idle ; idle is final.
    A token can be put on sale again (idle -> on_sale). Pause/Unpause are self-loops on both places.
    censoring=True tolerates the extraction window: a silent 'already on sale before the window' start
    (creation before fromBlock) and a silent 'still on sale after the window' end (sale after toBlock)."""
    net = PetriNet("strict_auction")
    idle, sale = PetriNet.Place("idle"), PetriNet.Place("on_sale")
    net.places.update({idle, sale})
    def T(name, label, src, dst):
        t = PetriNet.Transition(name, label); net.transitions.add(t)
        petri_utils.add_arc_from_to(src, t, net); petri_utils.add_arc_from_to(t, dst, net)
    T("created", "AuctionCreated", idle, sale)
    T("successful", "AuctionSuccessful", sale, idle)
    T("cancelled", "AuctionCancelled", sale, idle)
    for p in (idle, sale):
        T(f"pause_{p.name}", "Pause", p, p)
        T(f"unpause_{p.name}", "Unpause", p, p)
    im, fm = Marking({idle: 1}), Marking({idle: 1})
    if censoring:
        src, snk = PetriNet.Place("window_start"), PetriNet.Place("window_end"); net.places.update({src, snk})
        T("tau_start", None, src, idle)
        T("tau_already_on_sale", None, src, sale)
        T("tau_end", None, idle, snk)
        T("tau_still_on_sale", None, sale, snk)
        im, fm = Marking({src: 1}), Marking({snk: 1})
    return net, im, fm


# ------------------------------------------------------------------ logs
def read_df():
    df = pd.read_csv(LOG_CSV, encoding="utf-8-sig", dtype={"case_id": str})
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df.sort_values(["case_id"] + ORDER, kind="stable").reset_index(drop=True)


def to_log(df):
    """Same conversion as the original script (load_csv): sort by case + block/log index, then convert."""
    d = df.sort_values(["case_id"] + ORDER, kind="stable").rename(
        columns={"case_id": "case:concept:name", "activity": "concept:name", "timestamp": "time:timestamp"})
    d["case:concept:name"] = d["case:concept:name"].astype(str)
    return pm4py.convert_to_event_log(d)


def shuffle_df(df, seed):
    """Shuffle the events INSIDE each multi-event trace; the (timestamp, block, log_index) slots keep their sorted
    order and are re-assigned to the permuted events, so the shuffled order is the order PM4Py reads."""
    rng = random.Random(seed)
    parts, changed = [], 0
    for cid, g in df.groupby("case_id", sort=True):
        g = g.copy()
        if len(g) >= 2:
            acts = g[["activity", "resource", "transaction_id", "details"]].to_numpy().tolist()
            perm = list(range(len(acts))); rng.shuffle(perm)
            new = [acts[i] for i in perm]
            changed += [a[0] for a in new] != [a[0] for a in acts]
            g[["activity", "resource", "transaction_id", "details"]] = new
        parts.append(g)
    return pd.concat(parts, ignore_index=True), changed


# ------------------------------------------------------------------ metrics
def evaluate(log, model, precision=True):
    net, im, fm = model
    diag = pm4py.conformance_diagnostics_alignments(log, net, im, fm)
    fit = pm4py.fitness_alignments(log, net, im, fm)
    prec = None
    if precision:
        try:
            prec = float(pm4py.precision_alignments(log, net, im, fm))
        except Exception as e:
            print("precision failed:", e)
    lf = float(fit["log_fitness"])
    conform = sum(1 for d in diag if not any(C.count_moves(d["alignment"])))
    return {"traces": len(log), "events": sum(len(t) for t in log),
            "avg_trace_fitness": round(float(fit["average_trace_fitness"]), 6), "log_fitness": round(lf, 6),
            "precision": None if prec is None else round(prec, 6),
            "f_measure": None if not prec else round(2 * lf * prec / (lf + prec), 6),
            "conformant_traces": conform, "conformant_share": round(conform / len(log), 6),
            "log_moves": sum(len(C.count_moves(d["alignment"])[0]) for d in diag),
            "model_moves": sum(len(C.count_moves(d["alignment"])[1]) for d in diag)}, diag


def empty_trace_alignment(model):
    net, im, fm = model
    a = ali_algo.apply(Trace(), net, im, fm)
    return {"cost": a["cost"], "visible_steps": sum(1 for _, m in a["alignment"] if m not in (None, ">>")),
            "silent_steps": sum(1 for _, m in a["alignment"] if m is None), "alignment": a["alignment"]}


def main():
    print(f"pm4py {pm4py.__version__} | pandas {pd.__version__} | python {sys.version.split()[0]}")
    df = read_df()
    sizes = df.groupby("case_id").size()
    multi_ids = set(sizes[sizes >= 2].index)
    first_act = df.groupby("case_id").activity.first()
    censored_ids = set(first_act[first_act != "AuctionCreated"].index)  # creation outside the window
    full, multi = to_log(df), to_log(df[df.case_id.isin(multi_ids)])
    censored = to_log(df[df.case_id.isin(censored_ids)])
    P, S, SL = permissive_model(), strict_model(), strict_model(censoring=True)
    res = {"versions": {"python": sys.version.split()[0], "pm4py": pm4py.__version__, "pandas": pd.__version__},
           "log": {"events": len(df), "traces": len(full), "traces_2plus": len(multi), "traces_creation_outside_window": len(censored),
                   "variants": int(df.groupby("case_id").activity.apply(">".join).nunique())}}

    # ---- step 2: baseline (permissive derived model)
    res["step2_permissive"] = {}
    for name, log in (("full_log", full), ("traces_2plus", multi)):
        m, diag = evaluate(log, P)
        res["step2_permissive"][name] = m
        print("permissive", name, m)
        if name == "full_log":
            pd.DataFrame([{"case_id": t.attributes["concept:name"], "events": len(t),
                           "variant": ">".join(e["concept:name"] for e in t), "fitness": d["fitness"], "cost": d["cost"]}
                          for t, d in zip(log, diag)]).to_csv(os.path.join(OUT, "permissive_per_trace.csv"), index=False)

    # ---- step 3: shuffle test (seeds 42..51), multi-event traces shuffled, single-event traces unchanged
    rows = []
    for seed in SEEDS:
        sdf, changed = shuffle_df(df, seed)
        if seed == 42:
            sdf.to_csv(os.path.join(OUT, "auction_logs_long_shuffled_seed42.csv"), index=False, encoding="utf-8-sig")
        slog_multi = to_log(sdf[sdf.case_id.isin(multi_ids)])
        mp, _ = evaluate(slog_multi, P, precision=False)
        ms, _ = evaluate(slog_multi, S, precision=False)
        msl, _ = evaluate(slog_multi, SL, precision=False)
        rows.append({"seed": seed, "traces_order_changed": changed,
                     "permissive_log_fitness": mp["log_fitness"], "permissive_avg_trace_fitness": mp["avg_trace_fitness"],
                     "permissive_conformant": mp["conformant_traces"],
                     "strict_log_fitness": ms["log_fitness"], "strict_avg_trace_fitness": ms["avg_trace_fitness"],
                     "strict_conformant": ms["conformant_traces"],
                     "strict_ct_log_fitness": msl["log_fitness"], "strict_ct_avg_trace_fitness": msl["avg_trace_fitness"],
                     "strict_ct_conformant": msl["conformant_traces"]})
        print("shuffle", rows[-1])
        if seed == 42:  # which shuffled orders does the censoring-tolerant strict model reject?
            _, dg = evaluate(slog_multi, SL, precision=False)
            pd.DataFrame([{"case_id": t.attributes["concept:name"], "variant": ">".join(e["concept:name"] for e in t),
                           "fitness": d["fitness"], "log_moves": ",".join(C.count_moves(d["alignment"])[0]),
                           "model_moves": ",".join(C.count_moves(d["alignment"])[1])}
                          for t, d in zip(slog_multi, dg)]).to_csv(os.path.join(OUT, "shuffled42_strict_ct_per_trace.csv"), index=False)
    sh = pd.DataFrame(rows); sh.to_csv(os.path.join(OUT, "shuffle_runs.csv"), index=False)
    res["step3_shuffle"] = {"seeds": SEEDS, "subset": "traces with >=2 events",
                            "summary": {c: {"mean": round(sh[c].mean(), 6), "std": round(sh[c].std(ddof=1), 6)}
                                        for c in sh.columns if c != "seed"}}

    # ---- step 4: minimal state rule (strict model) vs permissive model
    sdf42, _ = shuffle_df(df, 42)
    shuffled42_multi = to_log(sdf42[sdf42.case_id.isin(multi_ids)])
    res["step4_comparison"] = {}
    for lname, log in (("original_full", full), ("original_2plus", multi), ("shuffled_seed42_2plus", shuffled42_multi),
                       ("creation_outside_window", censored)):
        for mname, model in (("permissive", P), ("strict", S), ("strict_censoring_tolerant", SL)):
            m, _ = evaluate(log, model, precision=(lname != "shuffled_seed42_2plus"))
            res["step4_comparison"][f"{lname}|{mname}"] = m
            print(lname, mname, m)

    # ---- step 5: shortest path / empty trace
    res["step5_empty_trace"] = {}
    for mname, model in (("permissive", P), ("strict", S), ("strict_censoring_tolerant", SL)):
        e = empty_trace_alignment(model)
        res["step5_empty_trace"][mname] = {k: v for k, v in e.items() if k != "alignment"}
        print("empty trace", mname, res["step5_empty_trace"][mname])
    # check the thesis value 0.99917 on the original 41-trace log with the same formula
    old = to_log(pd.read_csv(os.path.join(DATA, "auction_logs_first_window.csv"),
                             encoding="utf-8-sig", dtype={"case_id": str}).assign(
        timestamp=lambda d: pd.to_datetime(d.timestamp, utc=True)))
    al = pm4py.conformance_diagnostics_alignments(old, *P)
    sum_cost, sum_bwc = sum(a["cost"] for a in al), sum(a["bwc"] for a in al)
    res["step5_empty_trace"]["thesis_log_check"] = {
        "traces": len(old), "events": sum(len(t) for t in old), "sum_alignment_cost": sum_cost, "sum_bwc": sum_bwc,
        "log_fitness_1_minus_cost_over_bwc": round(1 - sum_cost / sum_bwc, 6),
        "trace_costs": sorted(set(a["cost"] for a in al)), "per_trace_fitness_values": sorted(set(a["fitness"] for a in al))}
    print("thesis check", res["step5_empty_trace"]["thesis_log_check"])
    json.dump(res, open(os.path.join(OUT, "strict_models_results.json"), "w"), indent=1, default=str)
    print("DONE exploratory analysis")


if __name__ == "__main__":
    main()
