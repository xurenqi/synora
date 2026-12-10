"""Ablate persisted typed edges and train relation weights on official train only.
TimlMemBench authors, CC BY 4.0. No holdout access. Reuse R1 rankings and graph.
"""
import argparse,json,sqlite3,sys,time
from collections import defaultdict
from pathlib import Path
import numpy as np
from timl_append_compare import NEW,load,measure
from timl_typed_relations import META,fnv,temporal
from timl_graph_compare import expand

NAMES=["shared_evidence","related_attribute","next_version","ended_interval"]
def features(root,base):
    sys.path.insert(0,str(root));from timl_train import H
    cached=json.loads(load(base/"timl-append-22e1166/rows.json","0cfaa3929228ba203d26e4b92055c76d0679b3bd11f0a73091beee4382330f42"))
    md=defaultdict(list)
    for name,h in META.items():
        for line in load(base/"timl-relation-meta"/(name+".jsonl"),h).splitlines():
            x=json.loads(line);md[x["world"]].extend(x["items"])
    db=sqlite3.connect((base/"typed-relations-v1/typed.db").as_uri()+"?mode=ro",uri=True)
    import hashlib
    assert hashlib.sha256((base/"typed-relations-v1/typed.db").read_bytes()).hexdigest()=="19256b16d9888a478f6d63aa870fb6c569f592028ede426ed9c88b9e42757bd7"
    out={}
    for split in ("train","dev"):
        old=[json.loads(load(root/f"{split}{i}.json",h)) for i,h in enumerate(H[split])]
        fresh=[json.loads(l) for i,h in enumerate(NEW[split]) for l in load(base/"timl-expanded"/f"{split}-{i}.jsonl",h).splitlines()]
        prev={q["id"]:q for q in cached[split]};rows=[]
        for w in old+fresh:
            docs=w["docs"];qs={q["id"]:q for q in w["questions"]};world=next(iter(qs)).split("__")[0];meta=[None]*len(docs)
            for m in md.pop(world):
                j=qs[m["q"]]["candidates"][m["i"]];assert meta[j] is None and len(docs[j])==m["len"] and fnv(docs[j])==m["h"];meta[j]=m
            assert all(meta)
            mats={k:np.zeros((len(docs),len(docs))) for k in NAMES[:3]}
            for i,j,k,v in db.execute("SELECT src,dst,kind,weight FROM edges WHERE world=?",(world,)):
                if k in mats:mats[k][i,j]=v
            for q in w["questions"]:
                r=prev.pop(q["id"]);cand=q["candidates"];assert r["gold"]==[j in q["gold"] and not q["unanswerable"] for j in cand] and r["forbidden"]==[j in q["forbidden"] for j in cand]
                mode=temporal(q["query"]);rank=r["base"];rr=np.array([1/(1+rank.index(i)) for i in range(len(cand))]);fs={}
                for initial in (1,3):
                    seed=np.zeros(len(cand));seed[rank[:initial]]=[1.,.8,.6][:min(initial,len(rank))]
                    cols=[]
                    for k in NAMES[:3]:
                        mat=mats[k][np.ix_(cand,cand)]
                        if k=="next_version":mat=mat if mode=="now" else mat.T if mode=="past" else np.zeros_like(mat)
                        cols.append(expand(mat,seed,1))
                    cols.append(np.array([-.5 if mode=="now" and meta[j]["to"] else 0. for j in cand]))
                    fs[initial]=np.column_stack(cols)
                rows.append(dict(r,mode=mode,rr=rr,features=fs))
        assert not prev;out[split]=rows
    assert not md;db.close();return out

def fit(rows,initial):
    # Explicit preference pairs only: gold > forbidden, and gold > unlabelled
    # with weaker weight. No assumed negative for every unlabelled item.
    xs=[];bs=[];ws=[];kinds=defaultdict(int)
    for r in rows:
        tail=r["base"][initial:];g=r["gold"];f=r["forbidden"];pairs=[]
        for i in tail:
            for j in tail:
                if i==j:continue
                if g[i] and not g[j]:pairs.append((i,j,1. if f[j] else .25,"gold_forbidden" if f[j] else "gold_unlabelled"))
                elif not g[i] and not f[i] and f[j]:pairs.append((i,j,.25,"unlabelled_forbidden"))
        norm=sum(p[2] for p in pairs)
        for i,j,w,k in pairs:
            xs.append(r["features"][initial][i]-r["features"][initial][j]);bs.append(r["rr"][i]-r["rr"][j]);ws.append(w/norm);kinds[k]+=1
    if not xs:return np.zeros(4),dict(kinds)
    x=np.array(xs);b=np.array(bs);w=np.array(ws);w/=w.sum();v=np.zeros(4)
    # Nonnegative projected logistic residual; positive ended coefficient penalizes ended.
    for _ in range(1200):
        err=1/(1+np.exp(np.clip(b+x@v,-30,30)))
        v=np.maximum(0,v+.2*(x.T@(w*err)-.015*v))
    return v,dict(kinds)

def scores(r,initial,policy,w):
    f=r["features"][initial];b=r["rr"]
    if policy=="R1":return b
    if policy=="prior_selected":return b+np.max(f[:,:3],axis=1)+f[:,3]
    if policy=="time_only":return b+f[:,3]
    if policy=="evidence_only":return b+f[:,0]
    if policy=="attribute_only":return b+f[:,1]
    if policy=="version_only":return b+f[:,2]
    if policy=="graph_only":return b+np.max(f[:,:3],axis=1)
    if policy=="learned":return b+f@w
    raise ValueError(policy)
def evaluate(rows,initial,w):
    methods=["R1","prior_selected","time_only","evidence_only","attribute_only","version_only","graph_only","learned"]
    rr=[]
    for r in rows:
        a=r["base"][:initial];tail=r["base"][initial:]
        orders={n:a+sorted(tail,key=lambda j:-scores(r,initial,n,w)[j]) for n in methods}
        rr.append(dict(r,orders={str(initial):orders}))
    return {n:measure(rr,n,initial,initial+2) for n in methods},rr

def main():
    p=argparse.ArgumentParser();p.add_argument("--root",required=True);p.add_argument("--base",required=True);a=p.parse_args();root=Path(a.root);base=Path(a.base);out=base/"typed-ablation-v1";out.mkdir(exist_ok=False);start=time.monotonic()
    ds=features(root,base);report={}
    for initial in (1,3):
        w,pairs=fit(ds["train"],initial)
        tr,_=evaluate(ds["train"],initial,w);dv,rr=evaluate(ds["dev"],initial,w)
        b=tr["R1"];eligible=[n for n,v in tr.items() if v["regressed"]==0 and v["forbidden_added"]<=b["forbidden_added"] and v["gold_added"]>=b["gold_added"]]
        chosen=max(eligible,key=lambda n:(tr[n]["gold_added"],tr[n]["complete"],-tr[n]["forbidden_added"],n=="R1"))
        errs=[]
        for r in rr:
            before=r["base"][:initial+2];after=r["orders"][str(initial)][chosen][:initial+2];g=r["gold"];f=r["forbidden"]
            lost=[i for i in before if g[i] and i not in after];added=[i for i in after if g[i] and i not in before]
            if lost or added:errs.append(dict(id=r["id"],mode=r["mode"],lost=lost,added=added,before=before,after=after))
        report[str(initial)]=dict(weights=dict(zip(NAMES,w.tolist())),pairs=pairs,chosen=chosen,train=tr,dev=dv,changes=errs)
    (out/"report.json").write_text(json.dumps(dict(results=report,seconds=time.monotonic()-start),indent=2))
    for k,v in report.items():
        print(k,"weights",v["weights"],"pairs",v["pairs"],"selected",v["chosen"])
        for s in ("train","dev"):print(s,json.dumps({n:[m["gold_added"],m["forbidden_added"],m["complete"],m["regressed"],m["improved"]] for n,m in v[s].items()}))
        print("changes",json.dumps(v["changes"]))
if __name__=="__main__":main()
