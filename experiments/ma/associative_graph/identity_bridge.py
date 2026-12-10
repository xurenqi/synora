"""Additive evidence-bound identity bridge on the original MA SQLite database.
Review records come from an authorized caller; no automatic candidate promotion.
The bridge is separate from legacy label-keyed facts and never rewrites them.
"""
import json
from graph import key
from source_annotation import VERSION

# Cardinality concerns the predicate itself, not the number of reachable endpoints.
SCHEMA={"likes":"multi","category":"multi","current_role":"single","birthplace":"single","located_in":"unknown","owns":"multi"}
PREDICATES={"喜欢":"likes","属于":"category","现任职业":"current_role","出生地":"birthplace","位于":"located_in","拥有":"owns"}

class IdentityBridge:
    def __init__(self,store):
        self.store=store;self.g=store.p.g;self.db=self.g.db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS identity_entities(
          owner TEXT,world TEXT,id TEXT,label TEXT,
          PRIMARY KEY(owner,world,id));
        CREATE TABLE IF NOT EXISTS identity_claims(
          owner TEXT,world TEXT,id TEXT,doc TEXT,version TEXT,proposal TEXT,
          subject TEXT,predicate TEXT,object TEXT,polarity INT,
          status TEXT CHECK(status IN ('accepted','withdrawn')),
          review TEXT NOT NULL,
          PRIMARY KEY(owner,world,id),
          UNIQUE(owner,doc,version,proposal),
          FOREIGN KEY(owner,doc,version,proposal) REFERENCES proposed_relations(owner,doc,version,id),
          FOREIGN KEY(owner,world,subject) REFERENCES identity_entities(owner,world,id),
          FOREIGN KEY(owner,world,object) REFERENCES identity_entities(owner,world,id));
        CREATE INDEX IF NOT EXISTS identity_outgoing ON identity_claims(owner,world,subject,predicate,status);
        CREATE TABLE IF NOT EXISTS identity_links(
          owner TEXT,world TEXT,src TEXT,dst TEXT,
          PRIMARY KEY(owner,world,src,dst),
          FOREIGN KEY(owner,world,src) REFERENCES identity_claims(owner,world,id),
          FOREIGN KEY(owner,world,dst) REFERENCES identity_claims(owner,world,id));
        """)
    def register(self,owner,world,identity,label):
        # Trusted explicit identity registry. No automatic name-based merging.
        if not all(isinstance(x,str) and x.strip() for x in (owner,world,identity,label)):raise ValueError("entity fields")
        with self.db:
            prev=self.db.execute("SELECT label FROM identity_entities WHERE owner=? AND world=? AND id=?",(owner,world,identity)).fetchone()
            if prev and prev[0]!=label:raise ValueError("immutable identity label")
            self.db.execute("INSERT OR IGNORE INTO identity_entities VALUES(?,?,?,?)",(owner,world,identity,label))
    def review(self,owner,doc,version,proposal,subject,object_,review_ref):
        # A trusted review binds both endpoints. Evidence/role are verified again.
        if not isinstance(review_ref,str) or not review_ref.strip():raise ValueError("review provenance required")
        version=VERSION+":"+version
        row=self.db.execute("""SELECT p.payload,p.nature,s.role,s.mode,d.body FROM proposed_relations p
          JOIN annotation_sources s USING(owner,doc) JOIN documents d ON (d.owner,d.id)=(p.owner,p.doc)
          WHERE p.owner=? AND p.doc=? AND p.version=? AND p.id=?""",(owner,doc,version,proposal)).fetchone()
        if not row:raise ValueError("unknown proposal")
        c=json.loads(row[0]);nature=row[1];role=row[2];mode=row[3];body=row[4]
        if c["status"]!="proposed" or body[c["lo"]:c["hi"]]!=c["evidence"]:raise ValueError("source evidence")
        if nature not in ("real","fiction"):raise ValueError("nonasserted scope")
        # Mixed/auto real proposals cannot be promoted through this bootstrap.
        if nature=="real" and (role!="user" or mode!="real"):raise ValueError("unconfirmed real context")
        world="real" if nature=="real" else "fiction:"+doc
        pred=PREDICATES.get(c["predicate"])
        if pred is None:raise ValueError("unsupported predicate")
        if c["subject_id"]=="authenticated_user" and subject!="authenticated_user":raise ValueError("speaker binding")
        if c["subject_id"]!="authenticated_user" and subject=="authenticated_user":raise ValueError("unresolved speaker cannot bind user")
        for ident,mention in ((subject,c["subject"]),(object_,c["object"])):
            e=self.db.execute("SELECT label FROM identity_entities WHERE owner=? AND world=? AND id=?",(owner,world,ident)).fetchone()
            if not e:raise ValueError("unregistered endpoint")
            if not (ident=="authenticated_user" and mention in ("我","本人")) and e[0]!=mention:raise ValueError("endpoint label mismatch")
        i=key(owner,world,doc,version,proposal)
        values=(owner,world,i,doc,version,proposal,subject,pred,object_,c["polarity"],"accepted",review_ref)
        with self.db:
            old=self.db.execute("SELECT * FROM identity_claims WHERE owner=? AND world=? AND id=?",(owner,world,i)).fetchone()
            if old:
                if tuple(old)!=values:raise ValueError("immutable review")
                return i
            self.db.execute("INSERT INTO identity_claims VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",values)
            if c["polarity"]==1:
                self.db.execute("""INSERT OR IGNORE INTO identity_links
                  SELECT a.owner,a.world,a.id,b.id FROM identity_claims a JOIN identity_claims b
                  ON a.owner=b.owner AND a.world=b.world AND a.object=b.subject
                  WHERE a.owner=? AND a.world=? AND a.id<>b.id AND (a.id=? OR b.id=?)
                  AND a.status='accepted' AND b.status='accepted' AND a.polarity=1 AND b.polarity=1""",(owner,world,i,i))
        return i
    def withdraw(self,owner,world,i):
        with self.db:
            cur=self.db.execute("UPDATE identity_claims SET status='withdrawn' WHERE owner=? AND world=? AND id=? AND status='accepted'",(owner,world,i))
            self.db.execute("DELETE FROM identity_links WHERE owner=? AND world=? AND (src=? OR dst=?)",(owner,world,i,i))
        return cur.rowcount
    def paths(self,owner,world,subject,r1,r2):
        if r1 not in SCHEMA or r2 not in SCHEMA:raise ValueError("unsupported query relation")
        if not self.db.execute("SELECT 1 FROM identity_entities WHERE owner=? AND world=? AND id=?",(owner,world,subject)).fetchone():return dict(state="missing_subject",paths=[])
        # Inspect all positive/negative reviewed claims for contradictions on each
        # traversed slot; absent cardinality does not establish a conflict.
        def slot(s,r):
            rows=list(self.db.execute("SELECT object,polarity FROM identity_claims WHERE owner=? AND world=? AND subject=? AND predicate=? AND status='accepted'",(owner,world,s,r)))
            pos={x[0] for x in rows if x[1]==1};neg={x[0] for x in rows if x[1]==-1}
            return pos, bool(pos&neg or SCHEMA[r]=="single" and len(pos)>1)
        mids,bad=slot(subject,r1)
        if bad:return dict(state="conflicting",paths=[])
        if not mids:return dict(state="missing_path",paths=[])
        out=[];missing=[];conflicts=[]
        for mid in sorted(mids):
            _,bad=slot(mid,r2)
            if bad:conflicts.append(mid);continue
            rows=list(self.db.execute("""SELECT a.id,b.id,b.object,a.doc,b.doc
              FROM identity_claims a JOIN identity_links l ON (a.owner,a.world,a.id)=(l.owner,l.world,l.src)
              JOIN identity_claims b ON (b.owner,b.world,b.id)=(l.owner,l.world,l.dst)
              WHERE a.owner=? AND a.world=? AND a.subject=? AND a.predicate=? AND a.object=?
              AND a.object=b.subject AND b.predicate=? AND a.status='accepted' AND b.status='accepted'
              AND a.polarity=1 AND b.polarity=1 ORDER BY a.id,b.id""",(owner,world,subject,r1,mid,r2)))
            if not rows:missing.append(mid)
            out.extend([list(r) for r in rows])
        state="conflicting" if conflicts else "partial" if missing and out else "missing_path" if missing else "resolved"
        if state=="resolved" and (SCHEMA[r1]=="unknown" and len(mids)>1 or SCHEMA[r2]=="unknown" and any(len(slot(m,r2)[0])>1 for m in mids)):state="ambiguous_cardinality"
        return dict(state=state,paths=out,missing=missing,conflicts=conflicts)
