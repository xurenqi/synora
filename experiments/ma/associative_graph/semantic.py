"""Incremental semantic edges. Model is supplied by existing MA encoder.
No model download, no fact promotion, and no cross-world semantic edges.
"""
import numpy as np

class SemanticIndex:
    def __init__(self,graph,encoder,version):
        self.g=graph;self.enc=encoder;self.version=version
        self.g.db.executescript("""
        CREATE TABLE IF NOT EXISTS vectors(
          owner TEXT, world TEXT, node TEXT, encoder TEXT, dim INTEGER, value BLOB,
          PRIMARY KEY(owner,world,node,encoder),
          FOREIGN KEY(owner,world,node) REFERENCES nodes(owner,world,id));
        CREATE INDEX IF NOT EXISTS vector_scope ON vectors(owner,world,encoder);
        """)
    def _norm(self,x):
        x=np.asarray(x,dtype="<f4")
        assert x.ndim==2 and np.isfinite(x).all()
        norm=np.linalg.norm(x,axis=1,keepdims=True)
        assert (norm>0).all()
        return x/norm
    def _existing(self,owner,world):
        r=list(self.g.db.execute("SELECT node,dim,value FROM vectors WHERE owner=? AND world=? AND encoder=? ORDER BY node",(owner,world,self.version)))
        if not r:return [],None
        return [x[0] for x in r],np.stack([np.frombuffer(x[2],dtype="<f4",count=x[1]) for x in r])
    def build(self,owner,world,k=3,threshold=.68,batch=16):
        # Research defaults, not learned thresholds. Incremental, idempotent.
        if not 1<=k<=10 or not 0<=threshold<=1 or not 1<=batch<=32:raise ValueError("invalid options")
        rows=list(self.g.db.execute("""SELECT n.id,n.label FROM nodes n
          WHERE owner=? AND world=? AND kind='chunk' AND length(trim(label))>0
          AND NOT EXISTS (SELECT 1 FROM vectors v WHERE v.owner=n.owner AND v.world=n.world
          AND v.node=n.id AND v.encoder=?) ORDER BY n.doc,n.lo,n.id""",(owner,world,self.version)))
        count=edges=0
        for off in range(0,len(rows),batch):
            block=rows[off:off+batch]
            vals=self._norm(self.enc.encode([r[1] for r in block]))
            with self.g.db:
                ids,old=self._existing(owner,world)
                for r,v in zip(block,vals):
                    i=r[0]
                    if old is not None:
                        sims=old@v
                        for j in np.argsort(-sims,kind="stable")[:k]:
                            if sims[j]<threshold:break
                            other=ids[j];s=float(np.clip(sims[j],0,1))
                            # Confidence is not semantic similarity; these are only
                            # association edges. Weight stores similarity.
                            self.g._edge(owner,world,i,other,"semantic:"+self.version,i,1.,s)
                            self.g._edge(owner,world,other,i,"semantic:"+self.version,i,1.,s)
                            edges+=2
                    self.g.db.execute("INSERT INTO vectors VALUES(?,?,?,?,?,?)",(owner,world,i,self.version,len(v),v.astype("<f4").tobytes()))
                    ids.append(i);old=v.reshape(1,-1) if old is None else np.vstack((old,v));count+=1
        return {"vectors_added":count,"directed_edges_added":edges}
    def retrieve(self,owner,world,query,k=3,hops=2,limit=10,spread=.7):
        if not 1<=k<=20 or not 0<=hops<=6 or not 1<=limit<=200 or not 0<=spread<=1:raise ValueError("invalid options")
        ids,x=self._existing(owner,world)
        if not ids:return []
        v=self._norm(self.enc.encode([query],is_query=True))[0]
        sims=x@v
        seeds={ids[i]:float(np.clip(sims[i],0,1)) for i in np.argsort(-sims,kind="stable")[:k] if sims[i]>0}
        best=seeds.copy();frontier=seeds;traces={}
        for _ in range(hops):
            nxt={}
            for src,score in frontier.items():
                for e in self.g.db.execute("SELECT dst,weight,kind FROM edges WHERE owner=? AND world=? AND src=?",(owner,world,src)):
                    dst,w,kind=e
                    if kind.startswith("semantic:") and kind!="semantic:"+self.version:continue
                    v=score*spread*w
                    if v>best.get(dst,0):
                        best[dst]=v;nxt[dst]=v;traces[dst]=(src,kind)
            frontier=dict(sorted(nxt.items(),key=lambda v:(-v[1],v[0]))[:200])
        result=[]
        for i in sorted(best,key=lambda i:(-best[i],i)):
            r=self.g.db.execute("SELECT * FROM nodes WHERE owner=? AND world=? AND id=?",(owner,world,i)).fetchone()
            if r["kind"] not in ("chunk","evidence"):continue
            result.append(dict(r,activation=best[i],seed=i in seeds,via=traces.get(i)))
            if len(result)>=limit:break
        return result
