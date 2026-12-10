"""Typed relation graph from official canonical metadata, no gold used for edges.
TimlMemBench CC BY 4.0 https://github.com/lyirs/TimlMemBench.
Reuse fixed shortlist results; diagnostic of available structured metadata, not extraction accuracy.
"""
import argparse,hashlib,json,re,sqlite3,sys,time
from collections import Counter,defaultdict
from pathlib import Path
from datetime import datetime
import numpy as np
from timl_append_compare import NEW,load,measure
from timl_graph_compare import expand
META={
"train-1-0":"6043e8e71a895d67436575a5b17deb290cf95a86ff2c3486d423080cc7bee8cd",
"train-1-1":"6f4d7f39b644275ad3ef0e4ab9865fc89fb5e560e726b022c9dbbc0d1a7691a2",
"train-1-2":"c2ade6e669bc1899bff0bf2786c33ff7f6acd940b7167b2c5b5124723e4729aa",
"train-1-3":"515af3a380d5a287b8e21f4a03f92939ae52c475bc6c1b704015e46a61d8930e",
"train-1-4":"1db0a5a2f56c299746f3c8c8c9ba877d23823ff3bcf83c24275db33bb063a79f",
"train-1-5":"2a20c01d0744352cab4aa90c006a604caf9da14a36d2924e1ef8d28b8ac56596",
"train-55-0":"a314dc45172cc99f4cedc0ee508861868232d03b8f505a971dead844a3188252",
"train-55-1":"c1574ba7be7ad1b5f8ffefaab81d71b8ff0b7794037e80ddf762ceb6499d4ca7",
"train-55-2":"fe0e8cf16beb409fcd435ac6531a67ac902a4c2020e4cb5a8d86b668b17a0087",
"dev-703-0":"3de8335864eaa5d1a034d32734a68edd5e7ceb5d6e3c22867acb8706c37812ce",
"dev-703-1":"cdbbb5dfb39a5434513f4173237b434bbdf5aa700b74c43c3809fd9e9d847d19",
"dev-729-0":"ccd0aec82cb81d26b41167ae7f7165c58c2d8d4274a35da5f95040900dd999b7",
"dev-729-1":"3cf2518958f1d4243fc794231e7aa08fad0656b7b074b462d2a588b8ed90d8b3"}
def fnv(s):
    h=2166136261
    for c in s:h=((h^ord(c))*16777619)&0xffffffff
    return h
def date(s):return datetime.fromisoformat(s) if s else None
def temporal(q):
    # Both or neither -> no temporal assumption.
    past=bool(re.search("以前|过去|当时|最初|之前|上次|曾经|旧规则|原来|那时候",q))
    now=bool(re.search("现在|当前|目前|最新|如今|现行",q))
    return "past" if past and not now else "now" if now and not past else "unknown"
def relations(docs,meta):
    for i,x in enumerate(meta):
        for j,y in enumerate(meta):
            if i==j:continue
            a=re.match(r"^(.+?) 的 (.+?) 为 ",docs[i]);b=re.match(r"^(.+?) 的 (.+?) 为 ",docs[j])
            same=bool(a and b and a[1]==b[1]);slot=same and bool(x["attribute"]) and x["attribute"]==y["attribute"]
            if same:yield i,j,"same_subject",1.
            if slot:
                yield i,j,"same_attribute",1.
                if x["to"] and y["from"] and date(x["to"])==date(y["from"]) and x["from"] and date(x["from"])<date(y["from"]):yield i,j,"next_version",1.
                if x["from"] and y["from"] and (not x["to"] or date(y["from"])<date(x["to"])) and (not y["to"] or date(x["from"])<date(y["to"])):yield i,j,"overlapping_version",1.
            # A common cited turn establishes evidence overlap, not entailment.
            def turns(z):return {t.split("__",1)[-1] for t in z["turns"]}
            u,v=turns(x),turns(y)
            if u&v:yield i,j,"shared_evidence",len(u&v)/len(u|v)
            p=set(x["attribute"].split("_"))-{"","rule","status","boundary","and","for","of"}
            q=set(y["attribute"].split("_"))-{"","rule","status","boundary","and","for","of"}
            if same and p&q and not slot:yield i,j,"related_attribute",len(p&q)/len(p|q)
def main():
    p=argparse.ArgumentParser();p.add_argument("--root",required=True);p.add_argument("--base",required=True);a=p.parse_args();base=Path(a.base);root=Path(a.root);out=base/"typed-relations-v1";out.mkdir(exist_ok=False)
    sys.path.insert(0,str(root));from timl_train import H
    oldrows=json.loads(load(base/"timl-append-22e1166/rows.json","0cfaa3929228ba203d26e4b92055c76d0679b3bd11f0a73091beee4382330f42"))
    md=defaultdict(list)
    for name,h in META.items():
        for line in load(base/"timl-relation-meta"/(name+".jsonl"),h).splitlines():
            w=json.loads(line);md[w["world"]].extend(w["items"])
    db=sqlite3.connect(out/"typed.db");db.execute("CREATE TABLE edges(world TEXT,src INT,dst INT,kind TEXT,weight REAL,PRIMARY KEY(world,src,dst,kind))")
    counts=Counter();allrows={};modes=Counter();start=time.monotonic()
    for split in ("train","dev"):
        old=[json.loads(load(root/f"{split}{i}.json",h)) for i,h in enumerate(H[split])]
        fresh=[json.loads(l) for i,h in enumerate(NEW[split]) for l in load(base/"timl-expanded"/f"{split}-{i}.jsonl",h).splitlines()]
        prev={q["id"]:q for q in oldrows[split]};rows=[]
        for wi,w in enumerate(old+fresh):
            docs=w["docs"];qs={q["id"]:q for q in w["questions"]};world=next(iter(qs)).split("__")[0];meta=[None]*len(docs)
            for m in md.pop(world):
                j=qs[m["q"]]["candidates"][m["i"]];assert meta[j] is None and len(docs[j])==m["len"] and fnv(docs[j])==m["h"];meta[j]=m
            assert all(meta)
            matrices={k:np.zeros((len(docs),len(docs))) for k in ("same_subject","same_attribute","next_version","overlapping_version","shared_evidence","related_attribute")}
            for i,j,k,v in relations(docs,meta):
                matrices[k][i,j]=v;counts[k]+=1;db.execute("INSERT INTO edges VALUES(?,?,?,?,?)",(world,i,j,k,v))
            for q in w["questions"]:
                r=prev.pop(q["id"]);cand=q["candidates"];assert r["gold"]==[i in q["gold"] and not q["unanswerable"] for i in cand] and r["forbidden"]==[i in q["forbidden"] for i in cand]
                rank=r["base"];mode=temporal(q["query"]);modes[split+":"+mode]+=1
                # Shared evidence and related attributes are distinct hints; subject alone,
                # same-slot overlap and conflict candidates never propagate as support.
                mat=np.maximum(matrices["shared_evidence"],matrices["related_attribute"])[np.ix_(cand,cand)]
                version=matrices["next_version"][np.ix_(cand,cand)]
                orders={}
                for initial in (1,3):
                    seeds=rank[:initial];tail=rank[initial:];s=np.zeros(len(cand));s[seeds]=[1.,.8,.6][:len(seeds)]
                    evidence=expand(mat,s,1)
                    timed=version if mode=="now" else version.T if mode=="past" else np.zeros_like(version)
                    support=np.maximum(evidence,expand(timed,s,1))
                    pri=np.zeros(len(cand))
                    if mode=="now":
                        for k,j in enumerate(cand):
                            if meta[j]["to"]:pri[k]=-.5
                    rr=np.array([1/(1+rank.index(i)) for i in range(len(cand))])
                    d={"R1":rank}
                    for label,val in [("evidence",evidence),("typed",support),("typed_time",support+pri)]:
                        for alpha in (.25,.5,1.):
                            d[label+"_"+str(alpha)]=seeds+sorted(tail,key=lambda i:-(rr[i]+alpha*val[i]))
                    orders[str(initial)]=d
                rows.append(dict(r,orders=orders))
        assert not prev;allrows[split]=rows
    assert not md;db.commit();db.close()
    report={}
    for initial,total in ((1,3),(3,5)):
        names=list(allrows["train"][0]["orders"][str(initial)]);tr={n:measure(allrows["train"],n,initial,total) for n in names};dv={n:measure(allrows["dev"],n,initial,total) for n in names}
        b=tr["R1"];ok=[n for n in names if tr[n]["regressed"]==0 and tr[n]["forbidden_added"]<=b["forbidden_added"] and tr[n]["gold_added"]>=b["gold_added"]]
        chosen=max(ok,key=lambda n:(tr[n]["gold_added"],tr[n]["complete"],-tr[n]["forbidden_added"],n=="R1"))
        report[str(initial)]=dict(chosen=chosen,train=tr,dev=dv,new_dev={n:measure([r for r in allrows["dev"] if r["new"]],n,initial,total) for n in names})
    result=dict(edges=counts,query_modes=modes,results=report,seconds=time.monotonic()-start)
    (out/"report.json").write_text(json.dumps(result,indent=2));(out/"rows.json").write_text(json.dumps(allrows))
    print("edges",dict(counts),"query modes",dict(modes))
    for k,r in report.items():
        print(k,"selected",r["chosen"])
        for split in ("train","dev","new_dev"):
            print(split,json.dumps({n:[v["gold_added"],v["forbidden_added"],v["complete"],v["regressed"],v["improved"]] for n,v in r[split].items()}))
if __name__=="__main__":main()
