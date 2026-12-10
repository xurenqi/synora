"""Prebuilt graph evaluation on previously selected official train/dev worlds.
TimlMemBench CC BY 4.0 https://github.com/lyirs/TimlMemBench.
No holdout read. World-wide graph is transductive; traversal restricted to question candidates.
"""
import argparse,hashlib,json,time,re,sys
from pathlib import Path
import numpy as np
from graph import Graph
from semantic import SemanticIndex
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def order(s):return np.argsort(-np.asarray(s),kind="stable").tolist()
def expand(adj,seed,hops=2):
    best=np.zeros(len(adj));front=seed.copy()
    for _ in range(hops):
        front=np.max(front[:,None]*adj*.7,axis=0)
        best=np.maximum(best,front)
    return best
def metrics(rows,name):
    out=dict(n=len(rows),answerable=0,top1=0,complete_top3=0,gold_top3=0,mrr=0.,forbidden_questions=0,forbidden_top1=0,forbidden_top3=0,changed=0,regressions=0,improvements=0)
    for q in rows:
        o=q["orders"][name];b=q["orders"]["R1"];g=q["gold"];f=q["forbidden"]
        out["changed"]+=int(o!=b)
        if any(g):
            out["answerable"]+=1;out["top1"]+=int(g[o[0]]);out["complete_top3"]+=int(sum(g[i] for i in o[:3])==sum(g));out["gold_top3"]+=sum(g[i] for i in o[:3])
            out["mrr"]+=next(1/(k+1) for k,i in enumerate(o) if g[i])
            before={i for i in b[:3] if g[i]};after={i for i in o[:3] if g[i]}
            out["regressions"]+=int((g[b[0]] and not g[o[0]]) or not before<=after)
            out["improvements"]+=int((g[o[0]] and not g[b[0]]) or bool(after-before))
        if any(f):
            out["forbidden_questions"]+=1;out["forbidden_top1"]+=int(f[o[0]]);out["forbidden_top3"]+=int(any(f[i] for i in o[:3]))
    out["mrr"]/=max(1,out["answerable"])
    return out
def main():
    p=argparse.ArgumentParser();p.add_argument("--root",required=True);p.add_argument("--out",required=True);a=p.parse_args()
    root=Path(a.root);out=Path(a.out);out.mkdir(exist_ok=False)
    sys.path.insert(0,str(root));from timl_train import H
    enc=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a")
    start=time.monotonic();allrows={};worlds=[];hashes={}
    for split in ("train","dev"):
        cache=root/"nli-fusion-ad4f5b6"/f"{split}_base.json"
        hashes[split]=sha(cache);old={q["id"]:q for q in json.loads(cache.read_text())}
        rows=[]
        for wi,h in enumerate(H[split]):
            path=root/f"{split}{wi}.json";assert sha(path)==h
            w=json.loads(path.read_text());docs=w["docs"];assert w["split"]==split
            owner=f"{split}:{wi}";g=Graph(out/f"{split}{wi}.db")
            for j,t in enumerate(docs):
                # All are synthetic benchmark canonical memory items, in one isolated
                # benchmark world; no inference of real-life personal facts.
                g.ingest(owner,str(j),t,[dict(start=0,end=len(t),nature="real")])
            si=SemanticIndex(g,enc,"bge-35bd35a");build=si.build(owner,"real")
            ids,x=si._existing(owner,"real");mapping={}
            for i,node in enumerate(ids):
                row=g.db.execute("SELECT doc FROM nodes WHERE owner=? AND world='real' AND id=?",(owner,node)).fetchone()
                mapping[node]=int(row[0])
            assert len(ids)==len(docs) and len(set(mapping.values()))==len(docs)
            vec=np.zeros((len(docs),x.shape[1]))
            for i,node in enumerate(ids):vec[mapping[node]]=x[i]
            adj=np.zeros((len(docs),len(docs)))
            for e in g.db.execute("SELECT src,dst,weight FROM edges WHERE owner=? AND kind=?",(owner,"semantic:bge-35bd35a")):
                adj[mapping[e[0]],mapping[e[1]]]=e[2]
            # Explicit same subject+relation key, parsed from canonical benchmark format only.
            slots=[re.match(r"^(.+?) 的 (.+?) 为 ",t) for t in docs]
            slot=np.zeros_like(adj)
            for i in range(len(docs)):
                for j in range(len(docs)):
                    if i!=j and slots[i] and slots[j] and slots[i].groups()==slots[j].groups():slot[i,j]=.8
            both=np.maximum(adj,slot)
            worlds.append(dict(split=split,world=wi,docs=len(docs),semantic_edges=int(np.count_nonzero(adj)),slot_edges=int(np.count_nonzero(slot)),build=build))
            qs=w["questions"];queries=si._norm(enc.encode([q["query"] for q in qs],is_query=True))
            for q,v in zip(qs,queries):
                b=old.pop(q["id"]);cand=q["candidates"];assert b["world"]==wi and b["docs"]==[docs[i] for i in cand]
                gold=[j in q["gold"] and not q["unanswerable"] for j in cand];forbidden=[j in q["forbidden"] for j in cand]
                assert b["gold"]==gold and b["forbidden"]==forbidden and b["order"]==order(b["base"])
                base=np.array(b["base"]);z=(base-base.mean())/max(.01,base.std())
                sims=vec[cand]@v;direct=order(sims);r1=b["order"];orders={"R1":r1,"BGE":direct}
                for label,full in [("semantic",adj),("typed",both)]:
                    mat=full[np.ix_(cand,cand)]
                    for seedname,rank in [("BGE",direct),("R1",r1)]:
                        seed=np.zeros(len(cand));seed[rank[0]]=1.
                        spread=expand(mat,seed)
                        # One seed + linked neighbors first, fallback to direct ranking.
                        linked=[i for i in order(spread) if spread[i]>0 and i!=rank[0]]
                        ranked=[rank[0]]+linked+[i for i in rank if i!=rank[0] and i not in linked]
                        orders[f"{seedname}_{label}_expand"]=ranked
                    # R1 top-three seeds: only outgoing support from other nodes.
                    seed=np.zeros(len(cand));seed[r1[:3]]=[1.,.8,.6][:len(r1[:3])]
                    support=expand(mat,seed)
                    for alpha in (.25,.5,1.,2.):
                        orders[f"R1_{label}_a{alpha}"]=order(z+alpha*support)
                rows.append(dict(id=q["id"],gold=gold,forbidden=forbidden,orders=orders))
            g.close()
        assert not old
        allrows[split]=rows
    names=list(allrows["train"][0]["orders"])
    train={n:metrics(allrows["train"],n) for n in names};dev={n:metrics(allrows["dev"],n) for n in names}
    # Predeclared train-only conservative selection, baseline always eligible.
    b=train["R1"]
    eligible=[n for n in names if n=="R1" or n.startswith("R1_") and train[n]["regressions"]==0 and train[n]["forbidden_top1"]<=b["forbidden_top1"] and train[n]["forbidden_top3"]<=b["forbidden_top3"]]
    chosen=max(eligible,key=lambda n:(train[n]["top1"],train[n]["complete_top3"],train[n]["gold_top3"],train[n]["mrr"],-train[n]["forbidden_top3"],n=="R1"))
    report=dict(worlds=worlds,baseline_cache_sha256=hashes,train=train,dev=dev,selected_on_train=chosen,seconds=time.monotonic()-start)
    (out/"report.json").write_text(json.dumps(report,indent=2));(out/"rows.json").write_text(json.dumps(allrows))
    print(json.dumps(report))
if __name__=="__main__":main()
