"""Offline recall-preserving ranker research; no production integration.
Official TimlMemBench data (CC BY 4.0): https://github.com/lyirs/TimlMemBench.
Reuses the pinned content-only feature extractor; fit never reads holdout.
"""
import argparse,json,time
from pathlib import Path
import numpy as np
from timl_train import read,evaluate,fit,sig,BGESmallZhEmbedder

def pair_fit(rows,mean,scale,l2=.3):
    # Equal question weight, then equal positive-negative pair weight.
    ds=[];ws=[]
    for _,x,base,g,f in rows:
        z=np.clip((x-mean)/scale,-4,4)
        if not g.any() or g.all():continue
        d=(z[g,None,:]-z[None,~g,:]).reshape(-1,z.shape[1])
        ds.append(d);ws.append(np.full(len(d),1/len(d)))
    if not ds:raise ValueError("no comparable pairs")
    d=np.concatenate(ds);weights=np.concatenate(ws)/len(ds)
    w=np.zeros(d.shape[1])
    for _ in range(400):
        w-=.08*(d.T@((sig(d@w)-1)*weights)+l2*w)
    return w,sum(len(x) for x in ds)

def ordered(row,p,alpha,beta,threshold):
    _,x,base,g,f=row
    z=np.clip((x-p["mean"])/p["scale"],-4,4)
    bad=sig(z@p["fw"]+p["fb"])
    score=(base-base.mean())/max(base.std(),.01)+alpha*(z@p["rw"])-beta*bad
    return [int(i) for i in np.argsort(-score,kind="stable") if bad[i]<threshold]

def baseline_order(row):
    return list(map(int,np.argsort(-row[2],kind="stable")))

def metrics(rows,ordering):
    ans=hit=complete=gold_count=gold_recalled=forb=bad1=bad3=empty=empty_select=0
    rr=0.
    for row in rows:
        _,_,_,g,f=row
        order=ordering(row);top=order[:3]
        if g.any():
            ans+=1;hit+=int(bool(order and g[order[0]]));complete+=int(sum(g[top])==sum(g))
            gold_count+=int(sum(g));gold_recalled+=int(sum(g[top]))
            rr+=next((1/(i+1) for i,j in enumerate(order) if g[j]),0.)
        else:empty+=1;empty_select+=int(bool(top))
        if f.any():
            forb+=1;bad1+=int(bool(order and f[order[0]]));bad3+=int(any(f[top]))
    return dict(n=len(rows),answerable=ans,top1=hit,complete_top3=complete,gold_total=gold_count,gold_recalled_top3=gold_recalled,mrr=rr/max(1,ans),forbidden_questions=forb,forbidden_top1=bad1,forbidden_top3=bad3,no_gold=empty,no_gold_selected=empty_select)

def preserves(rows,ordering):
    # Averages may hide regressions. Protect every baseline-retrieved gold
    # item in top3 and every baseline-correct first result on dev.
    for row in rows:
        g=row[3];old=baseline_order(row);new=ordering(row)
        if g[old[0]] and not (new and g[new[0]]):return False
        if not {i for i in old[:3] if g[i]}<={i for i in new[:3] if g[i]}:return False
    return True

def select(dev,p,allow_hard=False):
    base=metrics(dev,baseline_order);best=None;accepted=0
    for a in (0.,.125,.25,.5,1.,2.):
        for b in (0.,.125,.25,.5,1.):
            for th in ((1.1,.95,.85,.7) if allow_hard else (1.1,)):
                fn=lambda row:ordered(row,p,a,b,th)
                if not preserves(dev,fn):continue
                m=metrics(dev,fn)
                if m["mrr"]+1e-12<base["mrr"]:continue
                accepted+=1
                key=(m["top1"],m["gold_recalled_top3"],m["complete_top3"],-m["forbidden_top1"],-m["forbidden_top3"],m["mrr"],-a-b,th)
                if best is None or key>best[0]:best=(key,a,b,th,m)
    if best is None:raise RuntimeError("baseline fallback missing")
    return best[1:],base,accepted

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--root",required=True);ap.add_argument("--out",required=True);args=ap.parse_args()
    root=Path(args.root);out=Path(args.out);out.mkdir(parents=True,exist_ok=False);t=time.monotonic()
    enc=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a")
    tr=read(root,"train",enc);dev=read(root,"dev",enc)
    assert len(tr)==54 and len(dev)==26 and not {r[0] for r in tr}&{r[0] for r in dev}
    x=np.concatenate([r[1] for r in tr]);g=np.concatenate([r[3] for r in tr]);f=np.concatenate([r[4] for r in tr])
    m=x.mean(0);sd=np.maximum(x.std(0),.02);z=np.clip((x-m)/sd,-4,4)
    rw,pairs=pair_fit(tr,m,sd)
    mask=g|f;assert g.any() and f.any()
    fw,fb=fit(z[mask],f[mask]);p=dict(mean=m,scale=sd,rw=rw,fw=fw,fb=fb)
    # A deliberately conservative predeclared minimum, not evidence of adequacy.
    allow_hard=int(f.sum())>=50
    (a,b,th,v),base,count=select(dev,p,allow_hard)
    np.savez(out/"candidate.npz",**p,alpha=a,beta=b,threshold=th)
    report=dict(train_n=len(tr),train_pairs=len(x),pairwise_preferences=pairs,explicit_forbidden=int(f.sum()),allow_hard=allow_hard,dev_baseline=base,dev_candidate=v,alpha=a,beta=b,threshold=th,feasible=count,seconds=time.monotonic()-t,holdout_read=False)
    (out/"dev_report.json").write_text(json.dumps(report,indent=2));print(json.dumps(report))

if __name__=="__main__":main()
