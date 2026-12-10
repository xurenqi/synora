"""SQLite associative memory prototype. Trusted annotation input, not a classifier.
All offsets are Unicode code-point offsets into immutable original text.
"""
import hashlib,json,math,sqlite3
from contextlib import contextmanager

KINDS={"real","fiction","hypothesis","quote","speculation","unknown"}
def key(*parts):
    return hashlib.sha256(json.dumps(parts,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
def number(x):
    if not isinstance(x,(int,float)) or not math.isfinite(x) or not 0<=x<=1:
        raise ValueError("expected probability in [0,1]")
    return float(x)

class Graph:
    def __init__(self,path):
        self.db=sqlite3.connect(path)
        self.db.row_factory=sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS documents(
          owner TEXT, id TEXT, body TEXT NOT NULL, fingerprint TEXT NOT NULL,
          PRIMARY KEY(owner,id));
        CREATE TABLE IF NOT EXISTS nodes(
          owner TEXT, world TEXT, id TEXT, kind TEXT NOT NULL, label TEXT NOT NULL,
          doc TEXT, lo INTEGER, hi INTEGER, nature TEXT NOT NULL,
          PRIMARY KEY(owner,world,id),
          FOREIGN KEY(owner,doc) REFERENCES documents(owner,id));
        CREATE INDEX IF NOT EXISTS node_lookup ON nodes(owner,world,kind,label);
        CREATE TABLE IF NOT EXISTS edges(
          owner TEXT,world TEXT,src TEXT,dst TEXT,kind TEXT,
          evidence TEXT, confidence REAL NOT NULL CHECK(confidence BETWEEN 0 AND 1),
          weight REAL NOT NULL CHECK(weight BETWEEN 0 AND 1),
          PRIMARY KEY(owner,world,src,dst,kind,evidence),
          FOREIGN KEY(owner,world,src) REFERENCES nodes(owner,world,id),
          FOREIGN KEY(owner,world,dst) REFERENCES nodes(owner,world,id),
          FOREIGN KEY(owner,world,evidence) REFERENCES nodes(owner,world,id));
        CREATE TABLE IF NOT EXISTS facts(
          owner TEXT,world TEXT,id TEXT,subject TEXT,predicate TEXT,object TEXT,
          polarity INTEGER CHECK(polarity IN (-1,1)),confidence REAL,
          evidence TEXT,valid_from TEXT,valid_to TEXT,
          PRIMARY KEY(owner,world,id),
          FOREIGN KEY(owner,world,subject) REFERENCES nodes(owner,world,id),
          FOREIGN KEY(owner,world,object) REFERENCES nodes(owner,world,id),
          FOREIGN KEY(owner,world,evidence) REFERENCES nodes(owner,world,id));
        """)
    def close(self):self.db.close()
    def _node(self,o,w,k,label,doc=None,lo=None,hi=None,nature="unknown"):
        i=key(o,w,k,label,doc,lo,hi)
        self.db.execute("INSERT OR IGNORE INTO nodes VALUES(?,?,?,?,?,?,?,?,?)",(o,w,i,k,label,doc,lo,hi,nature))
        return i
    def _edge(self,o,w,s,d,k,e,c=1.,v=.8):
        self.db.execute("INSERT OR IGNORE INTO edges VALUES(?,?,?,?,?,?,?,?)",(o,w,s,d,k,e,number(c),number(v)))
    def ingest(self,owner,doc,body,spans=None):
        # A trusted caller supplies classifications. Gaps remain unknown.
        if not owner or not doc or not isinstance(body,str) or not body.strip():raise ValueError("invalid document")
        spans=list(spans or [])
        fp=key(body,spans)
        with self.db:
            old=self.db.execute("SELECT fingerprint FROM documents WHERE owner=? AND id=?",(owner,doc)).fetchone()
            if old:
                if old[0]!=fp:raise ValueError("immutable source ID")
                return False
            self.db.execute("INSERT INTO documents VALUES(?,?,?,?)",(owner,doc,body,fp))
            cursor=0
            for s in spans:
                a,b=s["start"],s["end"]
                if type(a) is not int or type(b) is not int or not cursor<=a<b<=len(body):raise ValueError("invalid span")
                if cursor<a:self._span(owner,doc,body,dict(start=cursor,end=a,nature="unknown"))
                self._span(owner,doc,body,s);cursor=b
            if cursor<len(body):self._span(owner,doc,body,dict(start=cursor,end=len(body),nature="unknown"))
        return True
    def _span(self,o,d,body,s):
        a,b=s["start"],s["end"];n=s["nature"]
        if n not in KINDS:raise ValueError("invalid nature")
        # Non-reality content is document-local, even if labels match.
        w="real" if n=="real" else f"{n}:{d}"
        root=self._node(o,w,"span",body[a:b],d,a,b,n)
        # Paragraphs and bounded chunks retain exact source coordinates.
        cursor=a
        while cursor<b:
            end=body.find("\n",cursor,b)
            end=b if end<0 else end+1
            para=self._node(o,w,"paragraph",body[cursor:end],d,cursor,end,n)
            self._edge(o,w,root,para,"contains",root);self._edge(o,w,para,root,"part_of",root)
            for lo in range(cursor,end,256):
                hi=min(lo+256,end);chunk=self._node(o,w,"chunk",body[lo:hi],d,lo,hi,n)
                self._edge(o,w,para,chunk,"contains",root);self._edge(o,w,chunk,para,"part_of",root)
            cursor=end
        for label in s.get("concepts",[]):
            if not isinstance(label,str) or not label.strip():raise ValueError("invalid concept")
            i=self._node(o,w,"concept",label,nature=n)
            self._edge(o,w,root,i,"mentions",root);self._edge(o,w,i,root,"mentioned_by",root)
        for f in s.get("facts",[]):
            # Explicit assertions only. Quoted/unknown/conditional facts remain semantic.
            if n not in {"real","fiction"} or f.get("asserted") is not True:raise ValueError("unverified assertion")
            lo,hi=f["start"],f["end"]
            if not a<=lo<hi<=b:raise ValueError("evidence outside scope")
            ev=self._node(o,w,"evidence",body[lo:hi],d,lo,hi,n)
            self._edge(o,w,root,ev,"contains",root);self._edge(o,w,ev,root,"part_of",root)
            subj,pred,obj=[f[k] for k in ("subject","predicate","object")]
            if not all(isinstance(v,str) and v.strip() for v in (subj,pred,obj)):raise ValueError("invalid fact")
            pol=f.get("polarity",1);c=number(f.get("confidence",1.))
            if type(pol) is not int or pol not in (-1,1):raise ValueError("invalid polarity")
            t,u=f.get("valid_from"),f.get("valid_to")
            if t is not None and u is not None and t>=u:raise ValueError("invalid interval")
            x=self._node(o,w,"concept",subj,nature=n);y=self._node(o,w,"concept",obj,nature=n)
            self.db.execute("INSERT INTO facts VALUES(?,?,?,?,?,?,?,?,?,?,?)",(o,w,key(ev,x,pred,y,pol,t,u),x,pred,y,pol,c,ev,t,u))
            for i in (x,y):
                self._edge(o,w,ev,i,"fact_entity",ev,c);self._edge(o,w,i,ev,"evidence",ev,c)
    def facts(self,owner,world="real",at=None):
        q="""SELECT s.label AS subject,f.predicate,t.label AS object,f.polarity,f.confidence,
        e.label AS evidence,e.doc,e.lo,e.hi,f.valid_from,f.valid_to FROM facts f
        JOIN nodes s ON (s.owner,s.world,s.id)=(f.owner,f.world,f.subject)
        JOIN nodes t ON (t.owner,t.world,t.id)=(f.owner,f.world,f.object)
        JOIN nodes e ON (e.owner,e.world,e.id)=(f.owner,f.world,f.evidence)
        WHERE f.owner=? AND f.world=?"""
        p=[owner,world]
        if at is not None:q+=" AND (valid_from IS NULL OR valid_from<=?) AND (valid_to IS NULL OR ?<valid_to)";p.extend([at,at])
        return [dict(r) for r in self.db.execute(q,p)]
    def activate(self,owner,world,labels,hops=3,limit=30):
        if not 0<=hops<=6 or not 1<=limit<=200:raise ValueError("invalid search bounds")
        frontier={r[0]:1. for label in labels for r in self.db.execute("SELECT id FROM nodes WHERE owner=? AND world=? AND kind='concept' AND label=?",(owner,world,label))}
        best=frontier.copy()
        for _ in range(hops):
            nxt={}
            for src,score in frontier.items():
                for r in self.db.execute("SELECT dst,weight FROM edges WHERE owner=? AND world=? AND src=?",(owner,world,src)):
                    v=score*.7*r[1]
                    if v>best.get(r[0],0):best[r[0]]=v;nxt[r[0]]=v
            frontier=dict(sorted(nxt.items(),key=lambda x:(-x[1],x[0]))[:200])
        ids=sorted(best,key=lambda i:(-best[i],i))[:limit]
        return [dict(self.db.execute("SELECT * FROM nodes WHERE owner=? AND world=? AND id=?",(owner,world,i)).fetchone(),activation=best[i]) for i in ids]
