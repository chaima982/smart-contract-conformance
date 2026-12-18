"""Approach 3: test of the rule checker. For every rule R1-R6, one synthetic order that violates it (P1-P6), plus a clean
order (P0). Each fault must be caught by its rule and only by it. Writes results/perturbation_all_rules*.csv.
Run:  python approach3_augur/perturbation_r1_r6.py"""
import json, sys, os
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
from declare_check import ACTIVITY_COL, CONSTRAINTS, CONFORME, NON_CONFORME, build_order_cases, evaluate_constraint
R = lambda cid: "R" + cid[1:]  # rule ids are R1-R6 (C1-C6 in the first version of the checker)
C, F, X = "OrderCreated", "OrderFilled", "OrderCanceled"
cases = {  # name: (events, expected violated rule, control rule expected compliant)
 "P0 clean: created then filled": ([(C, {"amount": 5}), (F, {"amountFilled": 2})], None, "C5"),
 "P1 created with amount 0": ([(C, {"amount": 0})], "C1", "C4"),
 "P2 filled with amountFilled 0": ([(C, {"amount": 5}), (F, {"amountFilled": 0})], "C2", "C5"),
 "P3 canceled without refund": ([(C, {"amount": 5}), (X, {"tokenRefund": 0, "sharesRefund": 0})], "C3", "C6"),
 "P4 created twice": ([(C, {"amount": 5}), (C, {"amount": 5})], "C4", "C1"),
 "P5 filled without creation": ([(F, {"amountFilled": 1})], "C5", "C2"),
 "P6 canceled without creation": ([(X, {"tokenRefund": 1, "sharesRefund": 0})], "C6", "C3"),
}
rows = []
for k, (name, (evs, _, _)) in enumerate(cases.items(), 1):
    oid = "0x" + f"{k:064x}"
    for j, (act, fields) in enumerate(evs):
        rows.append({"injection_case": name, ACTIVITY_COL: act, "event_args": json.dumps({"orderId": oid, **fields}), "block_number": k * 10 + j, "log_index": 0})
order_events = build_order_cases(pd.DataFrame(rows))
known = set(order_events[ACTIVITY_COL]); res = []
for cid, g in order_events.groupby("case_id", sort=False):
    acts = g[ACTIVITY_COL].tolist()
    for con in CONSTRAINTS:
        st, why = evaluate_constraint(acts, con, known, event_rows=g, complete_trace=True)
        res.append({"case": g["injection_case"].iloc[0], "rule": R(con["id"]), "status": st, "reason": why})
df = pd.DataFrame(res)
table = []
for name, (_, viol, ctrl) in cases.items():
    d = df[df.case == name].set_index("rule").status
    violated = [r for r, s in d.items() if s == NON_CONFORME]
    table.append({"case": name, "expected_violation": R(viol) if viol else "none", "violated_rules": ",".join(violated) or "none",
                  "control_rule": R(ctrl), "control_status": d[R(ctrl)], "as_expected": (violated == ([R(viol)] if viol else [])) and d[R(ctrl)] in (CONFORME,)})
t = pd.DataFrame(table); out = Path(__file__).resolve().parent / "results"
df.to_csv(out / "perturbation_all_rules_detail.csv", index=False); t.to_csv(out / "perturbation_all_rules.csv", index=False)
print(t.to_string(index=False))
