"""Minimal reproduction of the BPMN -> Petri net difference between PM4Py 2.7.23.11 and 2.7.23.15 on the loan model.
Run with each PM4Py version:
  python pm4py_version_bug/repro_pm4py_bpmn.py approach2_loan/model/demo_running_example.bpmn approach2_loan/data/event_log_original.csv"""
import sys, pm4py, pandas as pd
from pm4py.objects.petri_net.utils import reachability_graph
bpmn_path, csv_path = sys.argv[1], sys.argv[2]
print("pm4py", pm4py.__version__, "python", sys.version.split()[0])
bpmn = pm4py.read_bpmn(bpmn_path)
print("BPMN nodes", len(bpmn.get_nodes()), "flows", len(bpmn.get_flows()))
net, im, fm = pm4py.convert_to_petri_net(bpmn)
print("places", len(net.places), "transitions", len(net.transitions), "arcs", len(net.arcs))
print("labels", sorted(t.label for t in net.transitions if t.label))
rg = reachability_graph.construct_reachability_graph(net, im)
fired_labels = sorted({str(e.name) for e in rg.transitions})
reach = {l: any(l in n for n in fired_labels) for l in sorted({t.label for t in net.transitions if t.label})}
print("reachable labelled transitions", reach)
df = pd.read_csv(csv_path)
df["Timestamp"] = pd.to_datetime(df["Timestamp"])
f = pm4py.format_dataframe(df, case_id="Case ID", activity_key="Activity", timestamp_key="Timestamp")
log = pm4py.convert_to_event_log(f)
fit = pm4py.fitness_alignments(log, net, im, fm)
print("fitness", {k: round(v, 4) for k, v in fit.items() if isinstance(v, (int, float))})
print("transitions", sorted((t.name, t.label) for t in net.transitions))
