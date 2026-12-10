"""Frozen BGE features + small supervised discourse head, no truth classification.
Synthetic labels indicate supplied context, not verifiable factual truth.
"""
import argparse,json,time,hashlib
from pathlib import Path
import numpy as np
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
from ingest import classify
LABELS=["real","fiction","hypothesis","quote","speculation","unknown"]
def softmax(a):
    a=a-a.max(axis=-1,keepdims=True);e=np.exp(a);return e/e.sum(axis=-1,keepdims=True)
def encode(enc,texts):
    x=np.concatenate([enc.encode(texts[i:i+12]) for i in range(0,len(texts),12)])
    x=np.asarray(x,dtype=np.float64)
    return x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1e-9)
def flatten(d):
    return [(s,i) for i,k in enumerate(LABELS) for s in d[k]]
def fit(x,y):
    # Fixed L2 multinomial head; balanced corpus, frozen encoder.
    a=np.c_[x,np.ones(len(x))];w=np.zeros((a.shape[1],len(LABELS)));target=np.eye(len(LABELS))[y]
    for _ in range(800):
        e=softmax(a@w)-target
        reg=.015*w;reg[-1]=0
        w-=.5*(a.T@e/len(x)+reg)
    return w
def predictions(x,w):return softmax(np.c_[x,np.ones(len(x))]@w)
def assess(p,y,cut):
    pred=p.argmax(1);keep=p.max(1)>=cut
    routed=np.where(keep,pred,5)
    # A real proposal is never a routing authority, even with high confidence.
    routed=np.where(routed==0,5,routed)
    return dict(n=len(y),raw_correct=int((pred==y).sum()),proposals=int(keep.sum()),proposal_correct=int(((pred==y)&keep).sum()),false_real_proposals=int(((pred==0)&(y!=0)&keep).sum()),routed_correct=int((routed==y).sum()),routed_nonreal=int((routed!=5).sum()),routed_nonreal_correct=int(((routed==y)&(routed!=5)).sum()))
def main():
    a=argparse.ArgumentParser();a.add_argument("--corpus",required=True);a.add_argument("--out",required=True);args=a.parse_args();out=Path(args.out);out.mkdir(exist_ok=True)
    raw=Path(args.corpus).read_bytes();data=json.loads(raw)
    sets={k:flatten(data[k]) for k in ("train","dev","test")}
    assert len({t for rows in sets.values() for t,_ in rows})==sum(map(len,sets.values()))
    enc=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a");start=time.monotonic()
    tr,dv,te=[(encode(enc,[t for t,_ in sets[k]]),np.array([y for _,y in sets[k]])) for k in ("train","dev","test")]
    w=fit(*tr)
    dp=predictions(dv[0],w)
    # Dev-only selection: maximize coverage among thresholds with zero observed
    # wrong proposals. If no proposals meet criterion, abstain.
    cut=1.01
    for c in (.35,.45,.55,.65,.75,.85,.95):
        v=assess(dp,dv[1],c)
        if v["proposals"] and v["proposals"]==v["proposal_correct"]:cut=c;break
    p=predictions(te[0],w);y=te[1]
    rows=[]
    for (t,g),pr in zip(sets["test"],p):
        b=classify(t)[0]["nature"];pred=LABELS[int(pr.argmax())]
        rows.append(dict(text=t,gold=LABELS[g],rule=b,model=pred,confidence=float(pr.max()),accepted=bool(pr.max()>=cut)))
    np.savez(out/"context_head.npz",weights=w,cut=cut,labels=np.array(LABELS))
    report=dict(corpus_sha256=hashlib.sha256(raw).hexdigest(),sizes={k:len(v) for k,v in sets.items()},threshold=cut,dev=assess(dp,dv[1],cut),test=assess(p,y,cut),rule_correct=sum(r["rule"]==r["gold"] for r in rows),by_label={k:[sum(r["model"]==k for r in rows if r["gold"]==k),sum(r["gold"]==k for r in rows)] for k in LABELS},seconds=time.monotonic()-start,rows=rows)
    (out/"context_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!="rows"},ensure_ascii=False))
    for r in rows:
        if r["gold"]!=r["model"]:print(json.dumps(r,ensure_ascii=False))
if __name__=="__main__":main()
