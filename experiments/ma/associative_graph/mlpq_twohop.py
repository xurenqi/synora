"""Diagnostic 2-hop evidence retrieval on a pooled MLPQ triple subset.
Source seu-kse/MLPQ; dataset README GPLv3 badge, DBpedia-derived, attribution retained.
The pool is constructed from ALL sampled labelled paths, then query-specific labels
are used only for scoring. Closed pooled KB diagnostic, not an independent corpus.
No training or tuning on these samples.
"""
import argparse,hashlib,json,sqlite3,time,unicodedata
from pathlib import Path
from collections import defaultdict
import numpy as np
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
H={1:"913e9cd51b908bea1b645e9c148a07c829376a00379c690d6f2e2fe0e2ce88f5",501:"633bbaa9314ce8ff9d991dc2631699c0af07c0af5ed65bd59392f445897541a7",1501:"bc03be3eebc1404576517d4610ba9c2577aad358f1e3ccc85ffa4fa7490e23da",2501:"291c5272665d04d06bf67f2876e206014387ae92e5898aee838e79607873f59e",3501:"fd2d44c1bc0afd2688194dbac7a8eec178dfa0b5bfe7bd93aa47abdf9ed4be47",4501:"fe239d172fe18ea69fe6efd8300ec2ac909f4d57705dc945b56c4f821b806f6c",5501:"71a79fa55b7a771a93ffeda26e9fc22a99ace6b528eb3d0f5356642a62540c2b"}
# General schema descriptions fixed before evaluation, not per-question hints.
ZH={"developer":"开发者","type":"类型","parent":"母公司","foundation":"创建地点","products":"产品","operatingSystem":"操作系统","ui":"用户界面 ui","platforms":"平台","programmingLanguage":"编程语言","designer":"设计师","onlineservice":"在线服务","predecessor":"前任 前代","successor":"继任 后继","manufacturer":"制造商","family":"系列 家族","generation":"世代","format":"格式","icon":"图标","owner":"所有者","creatorcode":"创建者代码","genre":"类别","license":"许可协议"}
def norm(s):return unicodedata.normalize("NFKC",s).casefold().replace("_","").replace(" ","")
def label(s):return s.replace("_"," ")
def relation(s):return ZH.get(s,s)+" "+s
def enc(e,ss,q=False):
    x=np.concatenate([e.encode(ss[i:i+16],is_query=q) for i in range(0,len(ss),16)])
    return x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1e-9)
def rank(x):return np.argsort(-x,kind="stable").tolist()
def main():
    p=argparse.ArgumentParser();p.add_argument("--root",required=True);a=p.parse_args();root=Path(a.root);out=root/"diagnostic-v1";out.mkdir(exist_ok=False)
    rows=[]
    for b,h in H.items():
        raw=(root/f"block-{b}.jsonl").read_bytes();assert hashlib.sha256(raw).hexdigest()==h
        q=[json.loads(l) for l in raw.splitlines()];assert len(q)==24 and [r["line"] for r in q]==list(range(b,b+24));rows.extend(q)
    assert len(rows)==168 and len({r["line"] for r in rows})==168
    # Build a single shared corpus independent of individual query processing.
    triples=sorted(set(tuple(t) for r in rows for t in r["path"]));idx={t:i for i,t in enumerate(triples)}
    db=sqlite3.connect(out/"graph.db");db.executescript("CREATE TABLE triples(id INT PRIMARY KEY,s TEXT,r TEXT,o TEXT); CREATE TABLE links(src INT,dst INT,PRIMARY KEY(src,dst)); CREATE INDEX bysubject ON triples(s);")
    db.executemany("INSERT INTO triples VALUES(?,?,?,?)",[(i,*t) for i,t in enumerate(triples)])
    db.execute("INSERT INTO links SELECT a.id,b.id FROM triples a JOIN triples b ON a.o=b.s WHERE a.id<>b.id");db.commit()
    links=defaultdict(list)
    for i,j in db.execute("SELECT src,dst FROM links ORDER BY src,dst"):links[i].append(j)
    texts=[f"{label(s)} 的 {relation(r)} 为 {label(o)}" for s,r,o in triples]
    e=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a");start=time.monotonic()
    x=enc(e,texts);qs=[r["question"] for r in rows];qv=enc(e,qs,True);rv=enc(e,[relation(t[1]) for t in triples])
    # Exact name anchor is available equally to both lexical/graph policies.
    # Remove only an observed entity name (not a gold pivot) for second-stage scoring.
    mentions=[];masked=[]
    for q in qs:
        nq=norm(q);m=[s for s in {t[0] for t in triples} if len(norm(s))>=2 and norm(s) in nq]
        m=sorted(m,key=lambda s:(-len(norm(s)),s));mentions.append(m)
        for s in m[:1]:
            q=q.replace(s,"").replace(label(s),"")
        masked.append(q)
    mv=enc(e,masked,True)
    methods=["dense","anchored","followup_global","followup_graph","joint_graph"]
    stats={k:dict(n=0,first=0,complete2=0,complete4=0,gold2=0,gold4=0,ordered2=0) for k in methods};details=[]
    for qi,r in enumerate(rows):
        direct=x@qv[qi];anch=np.array([1. if s in mentions[qi][:1] else 0. for s,_,_ in triples]);score=direct+.3*anch
        a=rank(score);s=a[0];follow=.65*(rv@mv[qi])+.35*direct
        # Global second-step control uses identical follow-up score without graph.
        tail=sorted((j for j in a if j!=s),key=lambda j:-follow[j])
        local=sorted(links[s],key=lambda j:-follow[j]);gorder=[s]+local+[j for j in tail if j not in local]
        # Joint path inference scores candidate paths, not question labels.
        pairs=[(float(score[i]+follow[j]),i,j) for i in a[:5] for j in links[i]]
        if pairs:
            _,i,j=max(pairs,key=lambda z:(z[0],-z[1],-z[2]));joint=[i,j]+[k for k in a if k not in (i,j)]
        else:joint=a
        orders=dict(dense=rank(direct),anchored=a,followup_global=[s]+tail,followup_graph=gorder,joint_graph=joint)
        gold=[idx[tuple(t)] for t in r["path"]];assert len(set(gold))==2
        for k,o in orders.items():
            assert len(o)==len(triples) and len(set(o))==len(o)
            d=stats[k];d["n"]+=1;d["first"]+=int(o[0]==gold[0]);d["complete2"]+=int(set(gold)<=set(o[:2]));d["complete4"]+=int(set(gold)<=set(o[:4]));d["gold2"]+=len(set(gold)&set(o[:2]));d["gold4"]+=len(set(gold)&set(o[:4]));d["ordered2"]+=int(o[:2]==gold)
        details.append(dict(line=r["line"],gold=gold,orders={k:o[:4] for k,o in orders.items()},anchor=mentions[qi][:1],degree=len(links[s])))
    report=dict(n=len(rows),triples=len(triples),entities=len(set(t[0] for t in triples)|set(t[2] for t in triples)),links=db.execute("SELECT count(*) FROM links").fetchone()[0],anchors=sum(bool(m) for m in mentions),stats=stats,seconds=time.monotonic()-start)
    (out/"report.json").write_text(json.dumps(report,indent=2));(out/"rows.json").write_text(json.dumps(details,ensure_ascii=False));db.close();print(json.dumps(report))
if __name__=="__main__":main()
