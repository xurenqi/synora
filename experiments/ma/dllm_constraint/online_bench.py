"""Compare actual production proposal with online-resonance research variants.
Old two cohorts are diagnostics; fresh cohort is a single fixed holdout.
The primary candidates, gate and eligibility pipeline are unchanged.
"""
import json,os,statistics as st,time
from pathlib import Path
from unittest.mock import patch
from rebuild import ma_unified
from rebuild.ma_runtime import m2_recall
from .native_shadow import CASES as OLD
from .native_contrast import CASES as NEW
from .online_holdout import CASES as HOLDOUT
from .online_bound import variant
MODES=("original","plain","row_half","root_half")
def main():
 os.environ["SYNORA_MA_TOKENIZER"]="lexical"
 original=m2_recall.recall
 records=[]
 for cohort,cases in (("old",OLD),("new",NEW),("holdout",HOLDOUT)):
  for i,(episodes,queries) in enumerate(cases):
   rows=[];targets={}
   for k in (i,(i+1)%len(cases),(i+5)%len(cases),(i+9)%len(cases)):
    for ei,ep in enumerate(cases[k][0]):
     for j,txt in enumerate(ep):
      n=len(rows);ref=f"{n:032d}:user"
      rows.append(dict(id=ref,parent=f"{n-1:032d}:user" if j else "",day=20200+n/1440,text=txt))
      if k==i:targets[ei,j]=ref
   snap=(rows,set(),{},{});owner="online-bound-"+cohort+str(i)
   for j,(q,ei,ri) in enumerate(queries):
    target=targets.get((ei,ri))
    os.environ["SYNORA_MA_M2_MODE"]="off"
    base=ma_unified.propose(snap,owner,f"q{j}",q,{"route":"B"},20201*86400,[])
    os.environ["SYNORA_MA_M2_MODE"]="review"
    methods={}
    for mode in MODES:
     def run(*a,**kw):
      return original(*a,**kw) if mode=="original" else variant(*a,**kw,mode=mode)
     started=time.perf_counter()
     with patch.object(m2_recall,"recall",run):
      p=ma_unified.propose(snap,owner,f"q{j}",q,{"route":"B"},20201*86400,[])
     diag=p["diagnostics"].get("m2",{})
     assert diag.get("state")!="unavailable",(mode,diag)
     old=base["candidates"];pool=p["candidates"]
     assert pool[:len(old)]==old
     assert base["diagnostics"].get("gate_accepted")==p["diagnostics"].get("gate_accepted")
     methods[mode]=dict(extras=[x["ref"] for x in pool[len(old):]],diag=diag,
                       proposal_ms=(time.perf_counter()-started)*1000)
    records.append(dict(cohort=cohort,i=i,j=j,query=q,target=target,base=[x["ref"] for x in old],methods=methods))
    print("ONLINE_CASE",cohort,i,j,{k:v["extras"] for k,v in methods.items()},flush=True)
 def metrics(rs):
  pos=[r for r in rs if r["target"] is not None]
  neg=[r for r in rs if r["target"] is None]
  out=dict(queries=len(rs),positive=len(pos),base=sum(r["target"] in r["base"] for r in pos),methods={})
  for mode in MODES:
   ext=lambda r:r["methods"][mode]["extras"]
   hit=lambda r:r["target"] in r["base"]+ext(r)
   baseline=lambda r:r["target"] in r["base"]+r["methods"]["original"]["extras"]
   diags=[r["methods"][mode]["diag"] for r in rs if r["methods"][mode]["diag"].get("state")=="completed"]
   out["methods"][mode]=dict(recall=sum(hit(r) for r in pos),
      gained=sum(hit(r) and not baseline(r) for r in pos),lost=sum(baseline(r) and not hit(r) for r in pos),
      outside_pair=sum(int(v.split(":")[0])>=6 for r in neg for v in ext(r)),
      related_pair=sum(int(v.split(":")[0])<6 for r in neg for v in ext(r)),
      completed=len(diags),max_edges=max((d["edges"] for d in diags),default=0),
      max_nodes=max((d["nodes"] for d in diags),default=0),
      mean_core_ms=st.mean(d["ms"] for d in diags) if diags else 0,
      max_conservation_error=max((d.get("conservation_error",0) for d in diags),default=0),
      mean_rho_removed=st.mean(d.get("rho_removed_mean",0) for d in diags) if diags else 0)
  return out
 summary={name:metrics([r for r in records if name=="all" or r["cohort"]==name]) for name in ("old","new","holdout","all")}
 print("ONLINE_METRICS",json.dumps(summary,ensure_ascii=False),flush=True)
 Path("m2-online-bound.json").write_text(json.dumps(dict(summary=summary,records=records),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
