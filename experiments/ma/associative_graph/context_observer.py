"""Non-authoritative context proposals during graph ingestion.
Reuse frozen classifier; exact paragraph coordinates and provenance.
No automatic real-world fact creation or scope replacement.
"""
import hashlib,json
from pathlib import Path
import numpy as np
from context_head import LABELS,encode,predictions
from graph import key

class ContextObserver:
    def __init__(self,pipeline,encoder,checkpoint):
        self.p=pipeline;self.encoder=encoder
        path=Path(checkpoint)
        self.version="bge-context:"+hashlib.sha256(path.read_bytes()).hexdigest()
        with np.load(path,allow_pickle=False) as a:
            self.w=a["weights"].copy();self.cut=float(a["cut"])
            assert list(a["labels"])==LABELS and self.w.ndim==2
        self.p.g.db.executescript("""
        CREATE TABLE IF NOT EXISTS context_hints(
          owner TEXT,doc TEXT,version TEXT,lo INTEGER,hi INTEGER,
          nature TEXT,score REAL,accepted INTEGER,scores TEXT,
          PRIMARY KEY(owner,doc,version,lo,hi),
          FOREIGN KEY(owner,doc) REFERENCES documents(owner,id));
        """)
    def observe(self,owner,doc):
        db=self.p.g.db
        r=db.execute("SELECT body FROM documents WHERE owner=? AND id=?",(owner,doc)).fetchone()
        if not r:raise ValueError("unknown document")
        body=r[0];spans=[];offset=0
        # Fixed-size bounded views within original paragraphs, not semantic segmentation.
        for line in body.splitlines(keepends=True):
            for i in range(0,len(line),256):
                s=line[i:i+256]
                if s.strip():spans.append((offset+i,offset+i+len(s),s))
            offset+=len(line)
        existing={(r[0],r[1]) for r in db.execute("SELECT lo,hi FROM context_hints WHERE owner=? AND doc=? AND version=?",(owner,doc,self.version))}
        todo=[x for x in spans if x[:2] not in existing]
        if todo:
            probs=predictions(encode(self.encoder,[x[2] for x in todo]),self.w)
            with db:
                for (lo,hi,_),p in zip(todo,probs):
                    j=int(p.argmax());score=float(p[j])
                    db.execute("INSERT OR IGNORE INTO context_hints VALUES(?,?,?,?,?,?,?,?,?)",(owner,doc,self.version,lo,hi,LABELS[j],score,int(score>=self.cut),json.dumps(dict(zip(LABELS,map(float,p))))))
        return [dict(r) for r in db.execute("SELECT * FROM context_hints WHERE owner=? AND doc=? AND version=? ORDER BY lo",(owner,doc,self.version))]
    def ingest(self,owner,doc,body,**kw):
        result=self.p.ingest(owner,doc,body,**kw)
        hints=self.observe(owner,doc)
        return dict(result,context_hints=hints)
