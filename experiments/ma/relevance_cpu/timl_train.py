"""Train an R1 residual and explicit forbidden-memory head on official TimlMemBench.
Attribution: TimlMemBench authors, https://github.com/lyirs/TimlMemBench, CC BY 4.0.
Content-only projection, selected disjoint official worlds; no holdout fitting.
"""
import argparse,hashlib,json,time
from pathlib import Path
import numpy as np
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
from rebuild.ma_runtime.retrieval import signals,rank_weighted_rrf,cognitive_feature_vector_v2
from rebuild.ma_runtime.ranker import PARAMETERS
H={"train":["b7ee542d8fa2db3c7d423b629fdc24d9f1ad68c7c20f35470f74c5591fe18acd","f55c6d7978901d5b3d4a6b8258416cf950d65850de6fe591e6c3b7ac2e5e2f6c","2894d540e22540b21ddf54255393407202937781553300d4de36400749152a79","4c25546c2c74ce66dc36eb5ba4fd2034c35bc2871900e3852987220088f56f9c","acd2902546ce81fe7547566f2be2c5e199f7ce1913b48010fc35ef7854401b38","9e3008c1e49c6fb18738559547b9d49754232d4dcbcf5b3cfcadad4b0236498e"],"dev":["a5133f0f7e23e8810f199109a1bf3f90cd4e1e8833ac9ed0824604cbf41b251c","2359572459efe35aa38c733a0f1c006219e9f519c6fba1d534fb38ead3b56fe6","a9083fce8be33d7cc79c8f6476143b9c6ffb8ca80005bbc34de51045617d6146"],"holdout":["d02cf3f5479b27b6397c9ff35672ee9d2d2f1f1efef28c4eb48596e3677c5a8c","fbdce8deaf84ecd8d8deba4469f7233658a697ed8f86d7bbdb55bad99d067973","e745be68714c6584cf25fe5673b111c971d6b2cf317df54decbf990041d11f2d"]}
def read(root,split,enc):
    params=json.loads(PARAMETERS.read_text());out=[]
    for i,h in enumerate(H[split]):
        raw=(root/f"{split}{i}.json").read_bytes();assert hashlib.sha256(raw).hexdigest()==h
        w=json.loads(raw);assert w["split"]==split;docs=w["docs"]
        for q in w["questions"]:
            ids=q["candidates"];assert len(ids)==len(set(ids))
            assert set(q["gold"]+q["forbidden"])<=set(ids)
            rows=[dict(id=str(i),text=docs[i],parent="",day=1.) for i in ids]
            case=signals(rows,[dict(qid=q["id"],q=q["query"],day=2.,visible=[])],enc)[0]
            r={int(c["id"]):c for c in rank_weighted_rrf(case,**params["rrf"])}
            assert set(r)==set(ids)
            x=np.array([cognitive_feature_vector_v2(r[i],r[i]["score"]) + [r[i][k] for k in ("slot_miss","scalar_unmet","tail_uncov","bge_ctx","bm25_norm")] for i in ids])
            base=x[:,:22]@np.array(params["weights"])
            g=np.array([i in q["gold"] and not q["unanswerable"] for i in ids]);f=np.array([i in q["forbidden"] for i in ids])
            assert not np.any(g&f)
            out.append((q["id"],x,base,g,f))
    return out
def sig(x):return 1/(1+np.exp(-np.clip(x,-30,30)))
def fit(x,y):
    w=np.zeros(x.shape[1]);b=0.
    wt=np.where(y,0.5/max(1,sum(y)),0.5/max(1,sum(~y)))*len(y)
    for _ in range(300):
        e=(sig(x@w+b)-y)*wt
        w-=.08*(x.T@e/len(x)+.3*w);b-=.08*e.mean()
    return w,b
def scores(row,p,alpha,beta):
    _,x,base,g,f=row;z=np.clip((x-p["mean"])/p["scale"],-4,4)
    rel=sig(z@p["rw"]+p["rb"]);bad=sig(z@p["fw"]+p["fb"])
    s=(base-base.mean())/max(base.std(),.01)+alpha*rel-beta*bad
    return s,rel,bad
def evaluate(rows,p=None,alpha=0,beta=0,threshold=1.1):
    ans=forb=hit=cover=bad1=bad3=rr=empty=empty_select=selected=0
    for row in rows:
        _,_,base,g,f=row
        if p is None:s=base;bad=np.zeros(len(s))
        else:s,_,bad=scores(row,p,alpha,beta)
        order=[i for i in np.argsort(-s,kind="stable") if bad[i]<threshold];top=order[:3]
        selected+=len(top)
        if g.any():
            ans+=1;hit+=int(bool(order and g[order[0]]));cover+=int(sum(g[top])==sum(g))
            rr+=next((1/(i+1) for i,j in enumerate(order) if g[j]),0.)
        else:empty+=1;empty_select+=int(bool(top))
        if f.any():
            forb+=1;bad1+=int(bool(order and f[order[0]]));bad3+=int(any(f[top]))
    return dict(n=len(rows),answerable=ans,top1=hit,complete_top3=cover,mrr=rr/max(1,ans),forbidden_questions=forb,forbidden_top1=bad1,forbidden_top3=bad3,no_gold=empty,no_gold_selected=empty_select,selected=selected)
def main():
    a=argparse.ArgumentParser();a.add_argument("--root",required=True);a.add_argument("--mode",choices=["fit","test"],required=True);a=a.parse_args();root=Path(a.root);t=time.monotonic();enc=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a")
    if a.mode=="fit":
        tr=read(root,"train",enc);dev=read(root,"dev",enc)
        assert len(tr)==54 and len(dev)==26
        assert not {r[0] for r in tr}&{r[0] for r in dev}
        x=np.concatenate([r[1] for r in tr]);g=np.concatenate([r[3] for r in tr]);f=np.concatenate([r[4] for r in tr])
        m=x.mean(0);sd=np.maximum(x.std(0),.02);z=np.clip((x-m)/sd,-4,4)
        rw,rb=fit(z,g);mask=g|f;assert g.sum()>0 and f.sum()>0
        fw,fb=fit(z[mask],f[mask]);p=dict(mean=m,scale=sd,rw=rw,rb=rb,fw=fw,fb=fb)
        baseline=evaluate(dev);best=None
        for alpha in (0.,.5,1.,2.):
            for beta in (0.,.5,1.,2.):
                for th in (.55,.7,.85,1.1):
                    v=evaluate(dev,p,alpha,beta,th)
                    obj=(v["top1"]+v["complete_top3"]-v["forbidden_top3"]-.5*v["forbidden_top1"])/len(dev)
                    key=(obj,v["top1"],v["complete_top3"],-v["forbidden_top3"],-alpha-beta,th)
                    if best is None or key>best[0]:best=(key,alpha,beta,th,v)
        _,alpha,beta,th,v=best
        np.savez(root/"public_candidate.npz",**p,alpha=alpha,beta=beta,threshold=th)
        report=dict(train_n=len(tr),train_pairs=len(x),positive=int(g.sum()),explicit_forbidden=int(f.sum()),dev_baseline=baseline,dev_candidate=v,alpha=alpha,beta=beta,threshold=th,seconds=time.monotonic()-t)
        (root/"fit_report.json").write_text(json.dumps(report,indent=2));print(json.dumps(report))
    else:
        p=np.load(root/"public_candidate.npz",allow_pickle=False);rows=read(root,"holdout",enc);assert len(rows)==22
        a,b,th=map(float,[p["alpha"],p["beta"],p["threshold"]])
        report=dict(baseline=evaluate(rows),candidate=evaluate(rows,p,a,b,th),unfiltered_candidate=evaluate(rows,p,a,b,1.1),alpha=a,beta=b,threshold=th,seconds=time.monotonic()-t)
        (root/"test_report.json").write_text(json.dumps(report,indent=2));print(json.dumps(report))
if __name__=="__main__":main()
