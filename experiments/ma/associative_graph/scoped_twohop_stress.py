"""Independent synthetic stress diagnostic of a provenance-aware two-hop graph.
The structured query contract is supplied by a trusted caller. No natural language
entity linking or relation extraction is claimed. All fixtures are original.
"""
from collections import defaultdict,Counter
from pathlib import Path
import json,sqlite3,hashlib,random,time,argparse
from dataclasses import dataclass,asdict

@dataclass(frozen=True)
class Entity:
    id:str
    label:str
    world:str
    owner:str
    context:str
@dataclass(frozen=True)
class Fact:
    id:str
    owner:str
    world:str
    subject:str
    relation:str
    object:str
    source:str
    status:str="active"

class Graph:
    def __init__(self,path):
        self.db=sqlite3.connect(path)
        self.db.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE entities(owner TEXT,world TEXT,id TEXT,label TEXT,context TEXT,
          PRIMARY KEY(owner,world,id));
        CREATE INDEX names ON entities(owner,world,label,context);
        CREATE TABLE facts(owner TEXT,world TEXT,id TEXT,subject TEXT,relation TEXT,object TEXT,source TEXT,status TEXT,
          PRIMARY KEY(owner,world,id),
          FOREIGN KEY(owner,world,subject) REFERENCES entities(owner,world,id),
          FOREIGN KEY(owner,world,object) REFERENCES entities(owner,world,id));
        CREATE INDEX outgoing ON facts(owner,world,subject,relation,status);
        CREATE TABLE links(owner TEXT,world TEXT,src TEXT,dst TEXT,
          PRIMARY KEY(owner,world,src,dst),
          FOREIGN KEY(owner,world,src) REFERENCES facts(owner,world,id),
          FOREIGN KEY(owner,world,dst) REFERENCES facts(owner,world,id));
        """)
    def add(self,entities,facts):
        with self.db:
            self.db.executemany("INSERT INTO entities VALUES(?,?,?,?,?)",[(e.owner,e.world,e.id,e.label,e.context) for e in entities])
            self.db.executemany("INSERT INTO facts VALUES(?,?,?,?,?,?,?,?)",[(f.owner,f.world,f.id,f.subject,f.relation,f.object,f.source,f.status) for f in facts])
            self.db.execute("""INSERT OR IGNORE INTO links
                SELECT a.owner,a.world,a.id,b.id FROM facts a JOIN facts b
                ON a.owner=b.owner AND a.world=b.world AND a.object=b.subject
                WHERE a.id<>b.id AND a.status='active' AND b.status='active'""")
    def query(self,q):
        o,w,n,c,r1,r2=[q[k] for k in ("owner","world","name","context","r1","r2")]
        ids=[r[0] for r in self.db.execute("SELECT id FROM entities WHERE owner=? AND world=? AND label=? AND (?='' OR context=?)",(o,w,n,c,c))]
        if len(ids)!=1:return dict(state="ambiguous" if ids else "missing_subject",paths=[])
        paths=list(self.db.execute("""SELECT a.id,b.id,b.object FROM facts a
         JOIN links l ON (l.owner,l.world,l.src)=(a.owner,a.world,a.id)
         JOIN facts b ON (b.owner,b.world,b.id)=(l.owner,l.world,l.dst)
         WHERE a.owner=? AND a.world=? AND a.subject=? AND a.relation=? AND b.relation=?
           AND a.status='active' AND b.status='active' AND a.object=b.subject
         ORDER BY a.id,b.id""",(o,w,ids[0],r1,r2)))
        if not paths:return dict(state="missing_path",paths=[])
        if len({p[2] for p in paths})!=1:return dict(state="conflicting",paths=[list(p) for p in paths])
        return dict(state="resolved",paths=[list(p) for p in paths])

def fixture():
    es=[];fs=[];qs=[]
    def ent(o,w,i,n,c=""):
        es.append(Entity(i,n,w,o,c));return i
    def fact(o,w,i,s,r,t,status="active"):
        fs.append(Fact(i,o,w,s,r,t,"fixture:"+i,status));return i
    # 12 independent synthetic groups. No real user data.
    for i in range(12):
        o="fixture";w="real";p=f"g{i}";n=f"林{i}";mid=f"青岚{i}"
        a=ent(o,w,p+"a",n,"甲组");b=ent(o,w,p+"b",n,"乙组")
        m=ent(o,w,p+"m",mid,"食物");m2=ent(o,w,p+"m2",mid,"设备")
        t=ent(o,w,p+"t",f"水果{i}");u=ent(o,w,p+"u",f"工具{i}")
        first=fact(o,w,p+"f",a,"likes",m);second=fact(o,w,p+"s",m,"category",t)
        fact(o,w,p+"wrongf",b,"likes",m2);fact(o,w,p+"wrongs",m2,"category",u)
        old=ent(o,w,p+"old",f"旧分类{i}")
        fact(o,w,p+"obsolete",m,"category",old,"superseded")
        # Same spelling and relation in another world and another user.
        for oo,ww,suf in [(o,"fiction:story","fic"),("other","real","other")]:
            aa=ent(oo,ww,p+"a",n,"甲组");mm=ent(oo,ww,p+"m",mid,"食物");tt=ent(oo,ww,p+"t","错误分类"+suf+str(i))
            fact(oo,ww,p+"f",aa,"likes",mm);fact(oo,ww,p+"s",mm,"category",tt)
        q=dict(owner=o,world=w,name=n,context="甲组",r1="likes",r2="category")
        qs.append(dict(q,case="homonym_scoped",expected="resolved",gold=[first,second,t]))
        qs.append(dict(q,context="",case="ambiguous",expected="ambiguous",gold=None))
        # Missing second edge: same-name unrelated entity has matching relation.
        mm=ent(o,w,p+"miss",mid+"缺","食物");nn=ent(o,w,p+"miss2",mid+"缺","设备")
        aa=ent(o,w,p+"missing",n+"缺","甲组")
        fact(o,w,p+"mf",aa,"likes",mm);fact(o,w,p+"ms",nn,"category",u)
        qs.append(dict(q,name=n+"缺",case="missing",expected="missing_path",gold=None))
        # Conflicting active assertions: keep both evidence paths, do not decide truth.
        cm=ent(o,w,p+"confmid",mid+"冲");ca=ent(o,w,p+"conf",n+"冲","甲组")
        fact(o,w,p+"cf",ca,"likes",cm);fact(o,w,p+"cs1",cm,"category",t);fact(o,w,p+"cs2",cm,"category",u)
        qs.append(dict(q,name=n+"冲",case="conflict",expected="conflicting",gold=None))
        # Same entity has many wrong-relation distractors.
        for j in range(25):
            z=ent(o,w,p+f"d{j}",f"干扰{i}-{j}")
            fact(o,w,p+f"df{j}",m,"attribute_"+str(j),z)
    return es,fs,qs

def name_only(es,fs,q):
    # Identical typed relation contract, but name-only join ignores identity,
    # owner, world and active status. Diagnostic of unsafe join semantics.
    names={(e.owner,e.world,e.id):e.label for e in es}
    def name(f,side):return names[(f.owner,f.world,getattr(f,side))]
    paths=[]
    for a in fs:
        if name(a,"subject")!=q["name"] or a.relation!=q["r1"]:continue
        for b in fs:
            if b.relation==q["r2"] and name(a,"object")==name(b,"subject"):
                paths.append([a.owner,a.world,a.id,b.owner,b.world,b.id,b.object])
    return paths

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=False)
    es,fs,qs=fixture();g=Graph(out/"graph.db");g.add(es,fs)
    # Replay persisted graph after close; no query-specific graph rebuild.
    g.db.close();g.db=sqlite3.connect(out/"graph.db")
    counts=defaultdict(Counter);rows=[];start=time.monotonic()
    for q in qs:
        r=g.query(q);old=name_only(es,fs,q);c=counts[q["case"]];c["n"]+=1
        c["state_correct"]+=int(r["state"]==q["expected"])
        c["exact_resolved"]+=int(r["state"]=="resolved" and q["gold"] in r["paths"])
        c["name_only_has_path"]+=int(bool(old))
        c["name_only_cross_scope"]+=int(any(x[0]!=q["owner"] or x[1]!=q["world"] or x[3]!=q["owner"] or x[4]!=q["world"] for x in old))
        if q["gold"]:
            c["name_only_wrong_path"]+=int(any([x[2],x[5],x[6]]!=q["gold"] or x[:2]!=[q["owner"],q["world"]] or x[3:5]!=[q["owner"],q["world"]] for x in old))
        rows.append(dict(case=q["case"],name=q["name"],state=r["state"],expected=q["expected"],paths=r["paths"],name_only_paths=len(old)))
    # A physically injected wrong edge cannot bypass exact object-subject query validation.
    q=qs[2];g.db.execute("INSERT INTO links VALUES(?,?,?,?)",("fixture","real","g0mf","g0ms"));g.db.commit()
    assert g.query(q)["state"]=="missing_path"
    g.db.execute("DELETE FROM links WHERE owner='fixture' AND world='real' AND src='g0mf' AND dst='g0ms'");g.db.commit()
    counts=dict(counts);report=dict(entities=len(es),facts=len(fs),links=g.db.execute("SELECT count(*) FROM links").fetchone()[0],questions=len(qs),cases=counts,wrong_edge_rejected=True,seconds=time.monotonic()-start)
    (out/"report.json").write_text(json.dumps(report,indent=2));(out/"rows.json").write_text(json.dumps(rows,ensure_ascii=False));print(json.dumps(report));g.db.close()
if __name__=="__main__":main()
