"""Validation of Sol2bpmn: run ../Sol2bpmn.py in simple and detailed mode on 9 OpenZeppelin 4.9.6 contracts and a
flattened copy of Escrow (contracts/), convert each BPMN with PM4Py, and list the Solidity constructs of each contract.
Writes out/*.bpmn and sol2bpmn_validation.csv.  Run:  python sol2bpmn/validation/run_sol2bpmn.py"""
import subprocess, re, os, json, sys, warnings; warnings.filterwarnings("ignore")
import pandas as pd, pm4py
HERE=os.path.dirname(os.path.abspath(__file__)); S2B=os.path.join(HERE,"..","Sol2bpmn.py")
feat={"inheritance":r"\bcontract\s+\w+\s+is\b","modifier":r"\bmodifier\s+\w+","loop":r"\b(for|while)\s*\(","assembly":r"\bassembly\s*\{","delegatecall":r"delegatecall","fallback/receive":r"\b(fallback|receive)\s*\(",
      "library":r"\blibrary\s+\w+","try/catch":r"\btry\b","unchecked":r"\bunchecked\s*\{","emit":r"\bemit\s+\w+","revert":r"\brevert\b","external call":r"\.call\{|\.call\("}
rows=[]
for mode in ["simple","detail"]:
 for f in sorted(os.listdir(os.path.join(HERE,"contracts"))):
     src=open(os.path.join(HERE,"contracts",f),encoding="utf-8").read(); out=os.path.join(HERE,"out",f.replace(".sol",f"_{mode}.bpmn"))
     r=subprocess.run([sys.executable,S2B,os.path.join(HERE,"contracts",f),"-o",out]+(["--detail"] if mode=="detail" else []),capture_output=True,text=True,timeout=120)
     row={"mode":mode,"contract":f,"lines":src.count("\n"),"exit":r.returncode,"error":(r.stderr.strip().splitlines() or [""])[-1][:120]}
     for k,p in feat.items(): row[k]=bool(re.search(p,src))
     if r.returncode==0 and os.path.exists(out):
         x=open(out,encoding="utf-8").read()
         row.update(tasks=len(re.findall(r"<bpmn:(?:task|serviceTask|sendTask|userTask)\b",x)),gateways=len(re.findall(r"<bpmn:exclusiveGateway\b",x)),
                    end_events=len(re.findall(r"<bpmn:endEvent\b",x)),loop_markers=len(re.findall(r"standardLoopCharacteristics",x)))
         try:
             net,im,fm=pm4py.convert_to_petri_net(pm4py.read_bpmn(out)); row["pm4py_ok"]=True; row["visible_transitions"]=sum(1 for t in net.transitions if t.label)
         except Exception as e: row["pm4py_ok"]=False; row["error"]=str(e)[:120]
     rows.append(row)
df=pd.DataFrame(rows); df.to_csv(os.path.join(HERE,"sol2bpmn_validation.csv"),index=False)
print(df.drop(columns=["error"]).to_string(index=False)); print(df[["contract","error"]].to_string(index=False))
