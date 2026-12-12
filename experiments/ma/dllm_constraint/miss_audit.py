"""Diagnose exactly the seven observed misses, not a new accuracy benchmark.
Actual M2 proposal/eligibility is left unchanged. A single-seed diagnostic
may run even if production requires two families; its output never enters MA.
"""
import os,json,math
from collections import deque
from pathlib import Path
from unittest.mock import patch
from rebuild import ma_unified
from rebuild.ma_runtime import m2_recall
from rebuild.ma_runtime.retrieval import query_subject_intent,candidate_subject_profile
from rebuild.ma_runtime.structured_labels import explicit_values
from .native_shadow import CASES as OLD
from .native_contrast import CASES as NEW
from .online_holdout import CASES as HOLDOUT
from rebuild.ma_runtime.m2_v3.scale_invariant import run_si_diffusion

MISSES=(("old",7,1),("old",11,1),("new",0,1),("new",3,1),("new",5,0),("new",8,1),("holdout",5,1))
def inspect(rows,raw,query,day,encoder,eligible,excluded,target):
 g=m2_recall.DirectedGraph(rows,raw,day,query)
 seeds=g.seeds;seed_words={w for w,_ in seeds};terms=g.words[target]
 dist={w:0 for w in seed_words};todo=deque(sorted(seed_words))
 while todo:
  u=todo.popleft()
  if dist[u]>=10:continue
  for v,w in g.norm_adj[u]:
   if w>0 and v not in dist:dist[v]=dist[u]+1;todo.append(v)
 out=dict(seeds=seeds,families=g.families,target_terms=terms,target_eligible=target in eligible,
          target_excluded=target in excluded,distances={w:dist.get(w) for w in terms},
          query_cues=raw["results"][0]["cues"],single_seed_counterfactual=len(set(g.families[w] for w,_ in seeds))<2)
 if seeds:
  vs=encoder.encode([w for w,_ in seeds]);sim=vs@vs.T
  for i,(u,_) in enumerate(seeds):
   for j,(v,_) in enumerate(seeds):
    g.sim[u,v]=max(0.,min(1.,float(sim[i,j])))
  result=run_si_diffusion(g,seeds,delta=.5,eta=.38,gamma=1.8,beta=.05,rho_cap=.55,budget=m2_recall.BUDGET)
  def score(ref):
   ws=g.words[ref]
   return sum(result.scores.get(w,0.)*g.idf[w] for w in ws)/math.sqrt(max(1,len(ws)))
  ranked=sorted(((ref,score(ref)) for ref in eligible if ref not in excluded and ref in g.words and score(ref)>0),key=lambda p:(-p[1],p[0]))
  out.update(target_score=score(target),target_rank=next((i+1 for i,(r,s) in enumerate(ranked) if r==target),None),
             target_activated_terms={w:result.scores.get(w,0.) for w in terms},top=ranked[:5],
             visited_nodes=result.max_active_nodes,edges=result.edge_traversals,steps=result.steps,
             hit_edge_cap=result.hit_edge_cap,hit_node_cap_steps=result.hit_node_cap_steps)
 return out

def main():
 os.environ["SYNORA_MA_TOKENIZER"]="lexical";os.environ["SYNORA_MA_M2_MODE"]="review"
 original=m2_recall.recall;records=[]
 for cohort,i,j in MISSES:
  cases={"old":OLD,"new":NEW,"holdout":HOLDOUT}[cohort]
  rows=[];targets={}
  for k in (i,(i+1)%len(cases),(i+5)%len(cases),(i+9)%len(cases)):
   for ei,ep in enumerate(cases[k][0]):
    for ri,txt in enumerate(ep):
     n=len(rows);ref=f"{n:032d}:user"
     rows.append(dict(id=ref,parent=f"{n-1:032d}:user" if ri else "",day=20200+n/1440,text=txt))
     if k==i:targets[ei,ri]=ref
  q,ei,ri=cases[i][1][j];target=targets[ei,ri];by={r["id"]:r for r in rows};row=by[target];parent=by.get(row["parent"],{})
  observed=[]
  def audit(rows,raw,query,day,encoder,eligible,excluded):
   scores,diag=original(rows,raw,query,day,encoder,eligible,excluded)
   info=inspect(rows,raw,query,day,encoder,eligible,excluded,target)
   if diag["state"]=="completed":assert [p[0] for p in info["top"][:2]]==[p[0] for p in scores]
   observed.append(info)
   return scores,diag
  snap=(rows,set(),{},{});owner="online-bound-"+cohort+str(i)
  with patch.object(m2_recall,"recall",audit):
   p=ma_unified.propose(snap,owner,f"q{j}",q,{"route":"B"},20201*86400,[])
  diag=p["diagnostics"];md=diag.get("m2",{});assert md.get("state")!="unavailable",md
  refset={x["ref"] for x in p["candidates"]}
  self_q,other_q,_=query_subject_intent(q);self_r,other_r,_=candidate_subject_profile(row["text"],parent.get("text",""))
  info=observed[0] if observed else None
  if target in refset:reason="now_hit"
  elif not info:reason="not_triggered"
  elif not info["target_eligible"]:reason="target_ineligible"
  elif md.get("state")=="insufficient_seeds":reason="insufficient_seed_families"
  elif not any(info["distances"][w] is not None and info["distances"][w]>0 for w in info["target_terms"]):reason="no_nonseed_path_within_10"
  elif not info.get("target_score",0):reason="reachable_but_not_retained"
  elif info["target_rank"]>2:reason="readout_below_top2"
  else:reason="projection_or_dedup"
  rec=dict(cohort=cohort,i=i,j=j,query=q,target=row["text"],parent=parent.get("text",""),
      candidates=[dict(text=by[c["ref"]]["text"],retriever=c.get("retriever")) for c in p["candidates"]],
      reason=reason,statement=ma_unified._statement_body(row["text"]),subject_mismatch=bool((self_q and other_r) or (other_q and self_r)),
      explicit_values=explicit_values(q),diag=diag,trace=info)
  records.append(rec)
  print("MISS_AUDIT",json.dumps(rec,ensure_ascii=False,default=str),flush=True)
 Path("m2-miss-audit.json").write_text(json.dumps(records,ensure_ascii=False,indent=2,default=str))
if __name__=="__main__":main()
