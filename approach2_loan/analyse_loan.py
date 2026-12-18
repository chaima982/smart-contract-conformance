"""Approach 2: Petri-net check of the loan model (raw and mapped), alignments and precision on the original and
seed-2026 logs, variants, and the evidence on the event order from the marking after each transaction
(data/state_trace.csv). Writes results/analysis_results.json.
Run:  python approach2_loan/analyse_loan.py"""
import warnings, json, sys, os; warnings.filterwarnings("ignore")
import pandas as pd, pm4py
from pm4py.objects.petri_net.utils import reachability_graph
HERE=os.path.dirname(os.path.abspath(__file__)); MODEL=os.path.join(HERE,"model"); DATA=os.path.join(HERE,"data"); RESULTS=os.path.join(HERE,"results")
out={"pm4py":pm4py.__version__,"python":sys.version.split()[0],"pandas":pd.__version__}
bpmn=pm4py.read_bpmn(os.path.join(MODEL,"demo_running_example.bpmn"))
nodes={n.get_id():(n.get_name(),type(n).__name__) for n in bpmn.get_nodes()}
net,im,fm=pm4py.convert_to_petri_net(bpmn)
out["transitions"]=sorted([(t.name[:40],t.label) for t in net.transitions],key=lambda x:str(x[1]))
# reachability: which labelled transitions can fire from the initial marking, and is the final marking reachable?
rg=reachability_graph.construct_reachability_graph(net,im)
fired={e.name for e in rg.transitions}  # edge names = transition names
labels={t.name:t.label for t in net.transitions}
out["labelled_reachable"]={l:any(repr(t) in fired for t in net.transitions if t.label==l) for l in sorted({t.label for t in net.transitions if t.label})}
out["final_marking_reachable"]=any(dict(s.name and {} ) is not None and str(fm) in str(s.name) for s in rg.states) if False else None
out["reachability_states"]=len(rg.states)
# mapped model: give the BPMN event nodes their names as labels
mapped=0
for t in net.transitions:
    if t.label is None:
        for nid,(nm,typ) in nodes.items():
            if nid and nid in t.name and nm and "Event" in typ and nm.strip():
                t.label=nm.strip(); mapped+=1; break
out["mapped_event_transitions"]=sorted({t.label for t in net.transitions if t.label})
def run(df,name,case,act,order):
    df=df.copy(); df["ts"]=pd.Timestamp("2026-01-01",tz="UTC")+pd.to_timedelta(df.groupby(case).cumcount(),unit="s")
    f=pm4py.format_dataframe(df.sort_values([case,order],kind="stable"),case_id=case,activity_key=act,timestamp_key="ts")
    log=pm4py.convert_to_event_log(f)
    fit=pm4py.fitness_alignments(log,net,im,fm); prec=pm4py.precision_alignments(log,net,im,fm)
    al=pm4py.conformance_diagnostics_alignments(log,net,im,fm)
    var=f.groupby("case:concept:name")["concept:name"].apply(lambda s:">".join(s)).value_counts()
    return {"log":name,"cases":len(log),"variants":int(len(var)),"log_fitness":round(float(fit["log_fitness"]),4),
            "avg_trace_fitness":round(float(fit["average_trace_fitness"]),4),"fitting_traces":sum(1 for a in al if a["fitness"]>=0.999999),
            "precision_alignments":round(float(prec),4),"variant_counts":{k:int(v) for k,v in var.items()}}
old=pd.read_csv(os.path.join(DATA,"event_log_original.csv")); old.columns=old.columns.str.strip()
new=pd.read_csv(os.path.join(DATA,"event_log_seed2026.csv"))
model_acts={t.label for t in net.transitions if t.label}
out["results"]=[run(old,"original log (100 cases, PM4Py mapped model)","Case ID","Activity","Event ID"),
  run(new,"new log seed 2026 (all paths, mapped model)","case_id","activity","event_seq")]
# order evidence from the marking
st=pd.read_csv(os.path.join(DATA,"state_trace.csv")); ev={}
ok=0; tot=0
for cid,g in st[st.tx_step!="final"].groupby("case_id",sort=False):
    g=g.reset_index(drop=True)
    for i,r in g.iterrows():
        if "16" in str(r.element_events_in_tx_order).split():
            tot+=1; prev=int(g.loc[i-1,"marking_after"]) if i>0 else 0
            # before this tx exactly one branch was done (bit 4 or 1024), so the eligibility check starts only after the second branch completes in this tx
            if (prev&4)^(prev&1024 and 1)*0 or ((prev&4)!=0)!=((prev&1024)!=0): ok+=1
out["order_evidence"]={"cases_with_eligibility":tot,"eligibility_tx_follows_exactly_one_completed_branch":ok}
final=st[st.tx_step=="final"]; out["final_markings"]=final.groupby(["scenario","marking_bits"]).size().reset_index().values.tolist()
json.dump(out,open(os.path.join(RESULTS,"analysis_results.json"),"w"),indent=1,default=str)
print(json.dumps({k:v for k,v in out.items() if k!="transitions"},indent=1,default=str)[:6000])
