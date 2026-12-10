"""Fallback-only relevance screening; compare frozen R1 top2 to learned candidate gate.
No graph or query-label feature, no claim of answer entailment. Disjoint corpus splits.
"""
import argparse,json,time,hashlib
from pathlib import Path
import numpy as np
from fallback_learned_cases import WORLDS
from role_operation_probe import head
from intent_probe import probs
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
from rebuild.ma_runtime.retrieval import signals,rank_weighted_rrf,cognitive_feature_vector_v2
from rebuild.ma_runtime.ranker import PARAMETERS

FEATURES=["dense","margin_best","rrf_rank","bge_ctx","bm25_norm","ov_chain","slot_miss","scalar_unmet","tail_uncov","votes_all3"]
def extract(split,e,params):
 data=WORLDS[split]; docs=[x[0] for x in data];qs=[(q,[i] if j==1 else []) for i,row in enumerate(data) for j,q in enumerate(row) if j]
 cases=signals([dict(id=str(i),text=t,parent="",day=1.) for i,t in enumerate(docs)],[dict(qid=str(i),q=q,day=2.,visible=[]) for i,(q,g) in enumerate(qs)],e)
 rows=[];xx=[];yy=[]
 for case,(q,gold) in zip(cases,qs):
  cand=rank_weighted_rrf(case,**params["rrf"])
  order=sorted(cand,key=lambda x:(-float(np.array(cognitive_feature_vector_v2(x,x["score"]))@np.array(params["weights"])),int(x["id"])))
  best=max(x["bge_dense"] for x in cand);ix=[];ds=[]
  for rank,x in enumerate(order[:2]):
   d=int(x["id"]);ix.append(len(xx));ds.append(d)
   xx.append([float(x["bge_dense"]),float(best-x["bge_dense"]),rank,float(x["bge_ctx"]),float(x["bm25_norm"]),float(x["ov_chain"]),float(x["slot_miss"]),float(x["scalar_unmet"]),float(x["tail_uncov"]),float(x["votes_all3"])])
   yy.append(int(d in gold))
  rows.append(dict(q=q,gold=gold,docs=ds,ix=ix))
 return np.asarray(xx),np.asarray(yy),rows
def stat(rows,p,cut):
 ret=hit=wrong=unknown=covered=0
 for r in rows:
  kept=[d for d,i in zip(r["docs"],r["ix"]) if p[i]>=cut]
  h=len(set(kept)&set(r["gold"]));ret+=len(kept);hit+=h;wrong+=len(kept)-h
  unknown+=int(not r["gold"] and bool(kept));covered+=int(bool(r["gold"]) and h==len(r["gold"]))
 gold=sum(len(r["gold"]) for r in rows)
 return dict(returned=ret,matched=hit,non_gold=wrong,recall=hit/gold,precision=hit/max(ret,1),complete=covered,unsupported_nonempty=unknown)
def select(scores,labels):
 # Protect every baseline gold occurrence on dev. If no discrimination,
 # threshold falls to minimum positive, or -inf if no positive examples.
 pos=scores[labels==1];return float(min(pos)) if len(pos) else -1e9
def main():
 p=argparse.ArgumentParser();p.add_argument("--out",required=True);a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=False)
 e=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a");params=json.loads(PARAMETERS.read_text());start=time.monotonic()
 train=extract("train",e,params);dev=extract("dev",e,params);test=extract("test",e,params)
 tx,ty,_=train;dx,dy,dr=dev;xx,xy,xr=test
 report=dict(features=FEATURES,splits={k:dict(queries=len(v[2]),candidates=len(v[1]),positive_candidates=int(v[1].sum())) for k,v in zip(("train","dev","test"),(train,dev,test))},models={})
 arrays={}
 for name,cols in [("dense_only",[0]),("learned_dense",[0,1,2]),("learned_full",list(range(len(FEATURES))))]:
  mean=tx[:,cols].mean(0);std=np.maximum(tx[:,cols].std(0),.05)
  if name=="dense_only":dp=dx[:,0];xp=xx[:,0]
  else:
   w=head((tx[:,cols]-mean)/std,ty,2);dp=probs((dx[:,cols]-mean)/std,w)[:,1];xp=probs((xx[:,cols]-mean)/std,w)[:,1]
   arrays[name+"_w"]=w;arrays[name+"_mean"]=mean;arrays[name+"_std"]=std
  cut=select(dp,dy);arrays[name+"_cut"]=cut
  report["models"][name]=dict(cut=cut,dev=stat(dr,dp,cut),test=stat(xr,xp,cut))
  for r in xr:
   r[name]=[d for d,i in zip(r["docs"],r["ix"]) if xp[i]>=cut]
 report["baseline"]={ "dev":stat(dr,np.ones(len(dy)),0),"test":stat(xr,np.ones(len(xy)),0)}
 report["seconds"]=time.monotonic()-start;report["rows"]=xr
 (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2));np.savez(out/"heads.npz",**arrays)
 print(json.dumps({k:v for k,v in report.items() if k!="rows"},ensure_ascii=False))
if __name__=="__main__":main()
