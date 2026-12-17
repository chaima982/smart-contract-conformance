"""Tasks 2, 4, 5 (loan process): alignments (raw and mapped model), token replay and declarative rules on the same logs,
on the Caterpillar logs and on a clean log with injected faults. Seed 2026."""
import warnings, json, os, sys, random; warnings.filterwarnings("ignore")
import pandas as pd, pm4py
HERE=os.path.dirname(os.path.abspath(__file__)); A2=os.path.join(HERE,"..","approche2"); T34=os.path.join(HERE,"task3_4")
def load(p): n,i,f=pm4py.convert_to_petri_net(pm4py.read_bpmn(p)); return n,i,f
RAW=load(os.path.join(A2,"demo_running_example.bpmn")); MAP=load(os.path.join(T34,"demo_running_example_mapped.bpmn"))
def to_log(traces):
    rows=[(c,a,pd.Timestamp("2026-01-01",tz="UTC")+pd.Timedelta(seconds=k)) for c,t in traces.items() for k,a in enumerate(t)]
    df=pd.DataFrame(rows,columns=["case","act","ts"]); f=pm4py.format_dataframe(df,case_id="case",activity_key="act",timestamp_key="ts")
    return pm4py.convert_to_event_log(f)
# ---- declarative rules on one trace -> list of violated rule ids
ACC,REJ="Loan app accepted","Loan app rejected"
def rules(t):
    v=[]
    def first(a): return t.index(a) if a in t else None
    e=first("Assess Elegibility")
    if e is not None and not ("Assess Loan Risk" in t[:e] and "Appraise Property" in t[:e]): v.append("L1")   # eligibility after both branches
    if t.count("Enter Loan Application")!=1 or t[0]!="Enter Loan Application": v.append("L2")                 # exactly one entry, first
    c=first("Confirm Acceptance")
    if c is not None and "Confirmation request sent" not in t[:c]: v.append("L3")                              # confirm after request
    if (t.count(ACC)+t.count(REJ))!=1: v.append("L4")                                                            # exactly one end
    if ACC in t and ("Confirm Acceptance" not in t[:t.index(ACC)]): v.append("L5")                              # acceptance after confirmation
    if any(t.count(a)>1 for a in set(t)): v.append("L6")                                                          # no activity repeated
    return v
def evaluate(traces, net):
    n,i,f=net; log=to_log(traces)
    al=pm4py.conformance_diagnostics_alignments(log,n,i,f); tr=pm4py.conformance_diagnostics_token_based_replay(log,n,i,f)
    fa=pm4py.fitness_alignments(log,n,i,f); ft=pm4py.fitness_token_based_replay(log,n,i,f)
    try: pr=float(pm4py.precision_alignments(log,n,i,f))
    except Exception: pr=None
    per=[]
    for (cid,t),a,r in zip(traces.items(),al,tr):
        per.append({"case":cid,"align_fit":round(a["fitness"],4),"align_dev":a["fitness"]<0.999999,"replay_fit":round(r["trace_fitness"],4),
                    "replay_dev":r["trace_fitness"]<0.999999,"rules_violated":rules(t)})
    return per,{"log_fitness_align":round(float(fa["log_fitness"]),4),"precision_align":pr,"log_fitness_replay":round(float(ft["log_fitness"]),4)}
def summary(per): n=len(per); return {"cases":n,"align_flagged":sum(p["align_dev"] for p in per),"replay_flagged":sum(p["replay_dev"] for p in per),"rules_flagged":sum(bool(p["rules_violated"]) for p in per)}
out={"pm4py":pm4py.__version__,"python":sys.version.split()[0],"seed":2026}
# ---- generated logs (task 4/5)
old=pd.read_csv(os.path.join(A2,"event_log.csv")); old.columns=old.columns.str.strip()
gen_old={c:list(g.sort_values("Event ID")["Activity"]) for c,g in old.groupby("Case ID",sort=False)}
new=pd.read_csv(os.path.join(T34,"event_log_v2.csv")); gen_new={c:list(g.sort_values("event_seq")["activity"]) for c,g in new.groupby("case_id",sort=False)}
out["generated"]={}
for name,tr in [("original_100",gen_old),("seed2026_all_paths",gen_new)]:
    for mname,net in [("raw_model",RAW),("mapped_model",MAP)]:
        per,glob=evaluate(tr,net); s=summary(per); s.update(glob)
        s["rule_violations"]=pd.Series([r for p in per for r in p["rules_violated"]]).value_counts().to_dict()
        s["variants"]=len({tuple(t) for t in tr.values()}); out["generated"][f"{name}/{mname}"]=s
# ---- clean log in process order, then fault injection (task 2)
def process_order(t):
    t=[a for a in t]; br=[a for a in t if a in ("Assess Loan Risk","Appraise Property")]
    core=[a for a in t if a not in br]
    k=core.index("Assess Elegibility"); core=core[:k]+br+core[k:]
    if ACC in core and "Confirm Acceptance" in core:
        core.remove("Confirm Acceptance"); core.insert(core.index(ACC),"Confirm Acceptance")
    return core
complete={c:t for c,t in gen_new.items() if ACC in t}   # accepted cases only: the only complete runs of the generated contract
clean={c:process_order(t) for c,t in complete.items()}
rng=random.Random(2026)
def F(name,fn): return name,{c:fn(list(t)) for c,t in clean.items()}
def swap(t,a,b): i,j=t.index(a),t.index(b); t[i],t[j]=t[j],t[i]; return t
faults=[F("clean (no fault)",lambda t:t),
 F("F1 swap: eligibility before a branch",lambda t:swap(t,"Assess Elegibility",t[t.index("Assess Elegibility")-1])),
 F("F2 skip task: Appraise Property removed",lambda t:[a for a in t if a!="Appraise Property"]),
 F("F3 duplicate: Assess Loan Risk emitted twice",lambda t:t[:t.index("Assess Loan Risk")+1]+["Assess Loan Risk"]+t[t.index("Assess Loan Risk")+1:]),
 F("F4 missing end: Loan app accepted removed",lambda t:[a for a in t if a!=ACC]),
 F("F5 swap: confirmation before request",lambda t:swap(t,"Confirm Acceptance","Confirmation request sent")),
 F("F6 guard removed: accepted without confirmation",lambda t:[a for a in t if a!="Confirm Acceptance"])]
out["faults"]=[]
for name,tr in faults:
    per,glob=evaluate(tr,MAP); s=summary(per); s["fault"]=name; s.update(glob); out["faults"].append(s)
json.dump(out,open(os.path.join(HERE,"task2","loan_fault_injection.json"),"w"),indent=1,default=str)
rows=[[s["fault"],s["cases"],s["align_flagged"],s["replay_flagged"],s["rules_flagged"],s["log_fitness_align"],s["log_fitness_replay"]] for s in out["faults"]]
pd.DataFrame(rows,columns=["fault","cases","alignment_flags","replay_flags","rule_flags","align_log_fitness","replay_log_fitness"]).to_csv(os.path.join(HERE,"task2","loan_fault_table.csv"),index=False)
print(json.dumps(out["generated"],indent=1)); print(pd.DataFrame(rows,columns=["fault","n","align","replay","rules","fitA","fitR"]).to_string())
