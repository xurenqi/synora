"""Append-only graph recall comparison, official Timl train/dev only.
CC BY 4.0: TimlMemBench authors, https://github.com/lyirs/TimlMemBench.
Same-budget baseline, prebuilt graph, train-only selection. No holdout read.
"""
import argparse,hashlib,json,time,sys
from pathlib import Path
import numpy as np
from graph import Graph
from semantic import SemanticIndex
from timl_graph_compare import expand,order
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
from rebuild.ma_runtime.retrieval import signals,rank_weighted_rrf,cognitive_feature_vector_v2
from rebuild.ma_runtime.ranker import PARAMETERS
NEW={"train":["841e24b6a187fc2de6127be3fec230c15258991666b27c79d20dda3e2af0fc34","8b447f71616c4dd32b99fae34b0c82765504531ba6eca4d66f6bbd238599c161","b5b9dff6a009ab08dbb2d74315975e5c39278fa55591f97f9e0fcbf5aae5f567","9fc2990891e12cb1a5db2a541c48a7290f803c76f7a2b2ddaba6f699a2920af3"],"dev":["19e915c4431d28a2ddf83b0bcd95151c81499b453e09e026ff83c3d21f35251d","4a04ff47669c8e2ef77fb051a9a164881b172e22b09c6e8ff091bf04cc7306f4","e6f5b56f5f64e519e9c410ba3f9157f1f853ce53f8f397d35fec950040251e16"]}
CACHE={"train":"fdf59e9481281c97d9de26cbb4eb2d255090f0d28b8fed680adcb12044346cd2","dev":"a49ea3d072f60671bd24cb6fe163442cf500e4a8ceddb189641fd11d8ca8ea64"}
def load(p,h):
    b=p.read_bytes();assert hashlib.sha256(b).hexdigest()==h
    return b.decode()
def baseline(q,docs,enc,params):
    ids=q["candidates"];rows=[dict(id=str(i),text=docs[i],parent="",day=1.) for i in ids]
    case=signals(rows,[dict(qid=q["id"],q=q["query"],day=2.,visible=[])],enc)[0]
    r={int(c["id"]):c for c in rank_weighted_rrf(case,**params["rrf"])}
    assert set(r)==set(ids)
    x=np.array([cognitive_feature_vector_v2(r[i],r[i]["score"]) for i in ids])
    return x@np.array(params["weights"])
def measure(rows,name,initial,total):
    d=dict(n=len(rows),answerable=0,gold_initial=0,gold_added=0,gold_possible=0,complete=0,forbidden_added=0,forbidden_questions_added=0,unlabelled_added=0,added=0,regressed=0,improved=0,changed=0)
    for r in rows:
        base=r["base"];o=r["orders"][str(initial)][name];g=r["gold"];f=r["forbidden"];a=base[:initial];tail=o[initial:total];bt=base[initial:total]
        assert o[:initial]==a
        d["answerable"]+=int(any(g));d["gold_initial"]+=sum(g[i] for i in a);d["gold_possible"]+=sum(g[i] for i in range(len(g)) if i not in a)
        d["gold_added"]+=sum(g[i] for i in tail);d["complete"]+=int(any(g) and sum(g[i] for i in o[:total])==sum(g));d["forbidden_added"]+=sum(f[i] for i in tail);d["forbidden_questions_added"]+=int(any(f[i] for i in tail));d["unlabelled_added"]+=sum(not g[i] and not f[i] for i in tail);d["added"]+=len(tail)
        d["regressed"]+=int(not {i for i in bt if g[i]}<={i for i in tail if g[i]});d["improved"]+=int(bool({i for i in tail if g[i]}-{i for i in bt if g[i]}));d["changed"]+=int(tail!=bt)
    return d
def main():
    p=argparse.ArgumentParser();p.add_argument("--root",required=True);p.add_argument("--new",required=True);p.add_argument("--out",required=True);a=p.parse_args();root=Path(a.root);new=Path(a.new);out=Path(a.out);out.mkdir(exist_ok=False)
    sys.path.insert(0,str(root));from timl_train import H
    enc=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a");params=json.loads(PARAMETERS.read_text());start=time.monotonic();report={};allrows={};worldstat=[]
    for split in ("train","dev"):
        old=[json.loads(load(root/f"{split}{i}.json",h)) for i,h in enumerate(H[split])]
        fresh=[json.loads(line) for i,h in enumerate(NEW[split]) for line in load(new/f"{split}-{i}.jsonl",h).splitlines()]
        cache={q["id"]:q for q in json.loads(load(root/"nli-fusion-ad4f5b6"/f"{split}_base.json",CACHE[split]))};rows=[]
        assert len(fresh)==4 and len({w["world"] for w in old+fresh})==len(old+fresh)
        for wi,w in enumerate(old+fresh):
            assert w["split"]==split;docs=w["docs"];owner=f"{split}:{wi}";g=Graph(out/f"{split}{wi}.db")
            for j,t in enumerate(docs):g.ingest(owner,str(j),t,[dict(start=0,end=len(t),nature="real")])
            si=SemanticIndex(g,enc,"bge-35bd35a");build=si.build(owner,"real");ids,x=si._existing(owner,"real")
            mapping={r[0]:int(r[1]) for r in g.db.execute("SELECT id,doc FROM nodes WHERE owner=? AND kind='chunk'",(owner,))}
            adj=np.zeros((len(docs),len(docs)))
            for e in g.db.execute("SELECT src,dst,weight FROM edges WHERE owner=? AND kind=?",(owner,"semantic:bge-35bd35a")):
                i,j=mapping[e[0]],mapping[e[1]]
                if i!=j:adj[i,j]=max(adj[i,j],e[2])
            worldstat.append(dict(split=split,world=w["world"],questions=len(w["questions"]),docs=len(docs),build=build,document_edges=int(np.count_nonzero(adj)),new=wi>=len(old)))
            for q in w["questions"]:
                cand=q["candidates"];assert len(cand)==len(set(cand));gold=[i in q["gold"] and not q["unanswerable"] for i in cand];f=[i in q["forbidden"] for i in cand];assert not any(x and y for x,y in zip(gold,f))
                if q["id"] in cache:
                    b=cache.pop(q["id"]);assert b["docs"]==[docs[i] for i in cand] and b["gold"]==gold and b["forbidden"]==f
                    base=np.array(b["base"]);assert order(base)==b["order"]
                else:
                    assert wi>=len(old);base=baseline(q,docs,enc,params)
                rank=order(base);z=(base-base.mean())/max(base.std(),.01);mat=adj[np.ix_(cand,cand)];orders={}
                for initial in (1,3):
                    a=rank[:initial];tail=rank[initial:];seed=np.zeros(len(cand));seed[a]=[1.,.8,.6][:len(a)]
                    d={"R1":rank}
                    for hops in (1,2):
                        sup=expand(mat,seed,hops)
                        # Tail-only ranking; seed list is immutable.
                        d[f"graph{hops}"]=a+sorted(tail,key=lambda i:-sup[i])
                        for alpha in (.5,1.,2.):
                            d[f"blend{hops}_{alpha}"]=a+sorted(tail,key=lambda i:-(z[i]+alpha*sup[i]))
                    orders[str(initial)]=d
                rows.append(dict(id=q["id"],new=wi>=len(old),gold=gold,forbidden=f,base=rank,orders=orders))
            g.close()
        assert not cache and len(rows)==(94 if split=="train" else 57)
        assert len({q["id"] for q in rows})==len(rows);allrows[split]=rows
    for initial,total in ((1,3),(3,5)):
        names=list(allrows["train"][0]["orders"][str(initial)])
        tr={n:measure(allrows["train"],n,initial,total) for n in names};dv={n:measure(allrows["dev"],n,initial,total) for n in names}
        b=tr["R1"];eligible=[n for n in names if tr[n]["regressed"]==0 and tr[n]["forbidden_added"]<=b["forbidden_added"] and tr[n]["gold_added"]>=b["gold_added"]]
        chosen=max(eligible,key=lambda n:(tr[n]["gold_added"],tr[n]["complete"],-tr[n]["forbidden_added"],n=="R1"))
        report[f"{initial}+2"]=dict(chosen=chosen,train=tr,dev=dv,new_dev={n:measure([r for r in allrows["dev"] if r["new"]],n,initial,total) for n in ["R1",chosen]})
    result=dict(worlds=worldstat,results=report,seconds=time.monotonic()-start)
    (out/"report.json").write_text(json.dumps(result,indent=2));(out/"rows.json").write_text(json.dumps(allrows))
    for k,r in report.items():
        print(k,"selected",r["chosen"])
        for s in ("train","dev","new_dev"):print(s,json.dumps({n:v for n,v in r[s].items() if n in ("R1",r["chosen"],"graph1","graph2")}))
    print("worlds",len(worldstat),"documents",sum(w["docs"] for w in worldstat),"edges",sum(w["document_edges"] for w in worldstat),"seconds",result["seconds"])
if __name__=="__main__":main()
