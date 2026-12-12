"""Frozen candidate recall comparison with actual production M2.
Reuse two earlier synthetic cohorts for diagnostics, not independent validation.
Never suppress an ambiguous query's correction evidence or mutate proposals.
"""
import json,os,time,statistics as st
from pathlib import Path
from unittest.mock import patch
from rebuild import ma_unified
from rebuild.ma_runtime import m2_recall
from .native_shadow import CASES as OLD
from .native_contrast import CASES as NEW
from .source_trace import observe

def main():
 os.environ["SYNORA_MA_TOKENIZER"]="lexical"
 original=m2_recall.recall
 records=[]
 for cohort,cases in (("old",OLD),("new",NEW)):
  for i,(episodes,queries) in enumerate(cases):
   rows=[];targets={}
   for k in (i,(i+1)%len(cases),(i+5)%len(cases),(i+9)%len(cases)):
    for ei,ep in enumerate(cases[k][0]):
     for j,txt in enumerate(ep):
      n=len(rows);ref=f"{n:032d}:user"
      rows.append(dict(id=ref,parent=f"{n-1:032d}:user" if j else "",day=20200+n/1440,text=txt))
      if k==i:targets[ei,j]=ref
   by={r["id"]:r for r in rows}
   snap=(rows,set(),{},{});owner="source-trace-"+cohort+str(i)
   for j,(q,ei,ri) in enumerate(queries):
    target=targets.get((ei,ri)); captured=[]
    def trace(*args,**kwargs):
     base,diag=original(*args,**kwargs)
     ob=observe(*args,**kwargs)
     if ob is not None:
      assert [x["ref"] for x in ob["rows"][:2]]==[x[0] for x in base]
     captured.append(ob)
     return base,diag
    os.environ["SYNORA_MA_M2_MODE"]="off"
    p0=ma_unified.propose(snap,owner,f"q{j}",q,{"route":"B"},20201*86400,[])
    os.environ["SYNORA_MA_M2_MODE"]="review"
    with patch.object(m2_recall,"recall",trace):
     p=ma_unified.propose(snap,owner,f"q{j}",q,{"route":"B"},20201*86400,[])
    diag=p["diagnostics"].get("m2",{})
    assert diag.get("state")!="unavailable",diag
    old=p0["candidates"];pool=p["candidates"];assert pool[:len(old)]==old
    assert p0["diagnostics"].get("gate_accepted")==p["diagnostics"].get("gate_accepted")
    trace_result=captured[0] if captured else None
    base=[x["ref"] for x in old];extras=[x["ref"] for x in pool[len(old):]]
    alternatives={}
    if trace_result:
     for key in ("bound_mass","bound_resonance"):
      rank=sorted(trace_result["rows"],key=lambda r:(-r[key],-r["score"],r["ref"]))
      # Zero witness remains eligible; use old score as tie-break, no hard filter.
      alternatives[key]=[r["ref"] for r in rank[:2]]
    else:
     alternatives={key:extras for key in ("bound_mass","bound_resonance")}
    records.append(dict(cohort=cohort,i=i,j=j,query=q,target=target,base=base,extras=extras,
      alternatives=alternatives,trace=trace_result))
    print("SOURCE_CASE",cohort,i,j,"m2",diag.get("state"),"extras",extras,"alt",alternatives,flush=True)
 def metrics(rs):
  pos=[r for r in rs if r["target"] is not None]
  neg=[r for r in rs if r["target"] is None]
  trace=[r["trace"] for r in rs if r["trace"]]
  out=dict(queries=len(rs),positive=len(pos),ambiguous_or_missing=len(neg),
    base=sum(r["target"] in r["base"] for r in pos),traced=len(trace),
    max_error=max((r["conservation_error"] for r in trace),default=0),
    max_allocations=max((r["allocations"] for r in trace),default=0),
    mean_diagnostic_ms=st.mean(r["ms"] for r in trace) if trace else 0,methods={})
  for name in ("original","bound_mass","bound_resonance"):
   ext=lambda r:r["extras"] if name=="original" else r["alternatives"][name]
   out["methods"][name]=dict(
    recall=sum(r["target"] in r["base"]+ext(r) for r in pos),
    added_target=sum(r["target"] not in r["base"] and r["target"] in ext(r) for r in pos),
    outside_pair_extras=sum(int(v.split(":")[0])>=6 for r in neg for v in ext(r)),
    related_episode_extras=sum(int(v.split(":")[0])<6 for r in neg for v in ext(r)),
    changed=sum(ext(r)!=r["extras"] for r in rs))
  return out
 summary={name:metrics([r for r in records if name=="all" or r["cohort"]==name]) for name in ("old","new","all")}
 print("SOURCE_METRICS",json.dumps(summary,ensure_ascii=False),flush=True)
 Path("m2-source-trace.json").write_text(json.dumps(dict(summary=summary,records=records),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
