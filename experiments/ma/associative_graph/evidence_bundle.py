"""Read-only evidence bundles over reviewed MA claims.
Structured query plan is caller-supplied and untrusted as a language interpretation.
Temporal intervals are explicit reviewer metadata, not inferred from source text.
No fact creation or final answer generation.
"""
from datetime import date
import json
from identity_bridge import SCHEMA

class EvidenceBundle:
    def __init__(self,bridge):
        self.b=bridge;self.db=bridge.db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS identity_validity(
          owner TEXT,world TEXT,claim TEXT,valid_from TEXT,valid_to TEXT,
          review TEXT NOT NULL,
          PRIMARY KEY(owner,world,claim),
          FOREIGN KEY(owner,world,claim) REFERENCES identity_claims(owner,world,id));
        """)
    def set_interval(self,owner,world,claim,start,end,review):
        for v in (start,end):
            if v is not None and (not isinstance(v,str) or date.fromisoformat(v).isoformat()!=v):raise ValueError("date")
        if start and end and start>=end:raise ValueError("empty interval")
        if not (start or end) or not isinstance(review,str) or not review.strip():raise ValueError("interval review")
        values=(owner,world,claim,start,end,review)
        with self.db:
            prev=self.db.execute("SELECT * FROM identity_validity WHERE owner=? AND world=? AND claim=?",(owner,world,claim)).fetchone()
            if prev and tuple(prev)!=values:raise ValueError("immutable interval")
            self.db.execute("INSERT OR IGNORE INTO identity_validity VALUES(?,?,?,?,?,?)",values)
    def read(self,owner,world,subjects,r1,r2=None,object_=None,polarity=1,asof=None):
        if r1 not in SCHEMA or (r2 is not None and r2 not in SCHEMA) or type(polarity) is not int or polarity not in (-1,1):raise ValueError("query contract")
        if asof is not None and date.fromisoformat(asof).isoformat()!=asof:raise ValueError("asof")
        if not isinstance(subjects,list) or any(not isinstance(x,str) for x in subjects):raise ValueError("subject candidates")
        subjects=list(dict.fromkeys(subjects))
        valid=[x for x in subjects if self.db.execute("SELECT 1 FROM identity_entities WHERE owner=? AND world=? AND id=?",(owner,world,x)).fetchone()]
        def result(state,items=(),paths=(),missing=(),candidates=()):
            unique={x["claim"]:x for x in items}
            return dict(state=state,evidence=list(unique.values()),paths=list(paths),missing=list(missing),candidates=list(candidates),query_plan_verified=False)
        if not valid:return result("unknown_subject")
        if len(valid)!=1 or len(valid)!=len(subjects):return result("ambiguous_subject",candidates=valid)
        subject=valid[0]
        def fetch(s,r,o=None):
            rows=self.db.execute("""SELECT c.id,c.subject,c.predicate,c.object,c.polarity,c.doc,c.review,
              p.payload, a.source_ref,a.role,a.mode,a.digest,d.body,v.valid_from,v.valid_to,v.review
              FROM identity_claims c JOIN proposed_relations p
              ON (p.owner,p.doc,p.version,p.id)=(c.owner,c.doc,c.version,c.proposal)
              JOIN annotation_sources a ON (a.owner,a.doc)=(c.owner,c.doc)
              JOIN documents d ON (d.owner,d.id)=(c.owner,c.doc)
              LEFT JOIN identity_validity v ON (v.owner,v.world,v.claim)=(c.owner,c.world,c.id)
              WHERE c.owner=? AND c.world=? AND c.subject=? AND c.predicate=?
              AND c.status='accepted' AND (? IS NULL OR c.object=?)
              ORDER BY c.id""",(owner,world,s,r,o,o))
            out=[];unknown=[]
            for x in rows:
                p=json.loads(x[7]);assert x[12][p["lo"]:p["hi"]]==p["evidence"]
                item=dict(claim=x[0],subject=x[1],relation=x[2],object=x[3],polarity=x[4],doc=x[5],review=x[6],source_ref=x[8],source_role=x[9],source_mode=x[10],source_digest=x[11],quote=p["evidence"],lo=p["lo"],hi=p["hi"],valid_from=x[13],valid_to=x[14],interval_review=x[15])
                if x[13] or x[14]:
                    if asof is None:unknown.append(item);continue
                    if (x[13] and asof<x[13]) or (x[14] and asof>=x[14]):continue
                out.append(item)
            return out,unknown
        def conflicts(rows,pred):
            pos={x["object"] for x in rows if x["polarity"]==1}
            neg={x["object"] for x in rows if x["polarity"]==-1}
            both=pos&neg
            if both:return [x for x in rows if x["object"] in both]
            if SCHEMA[pred]=="single" and len(pos)>1:return [x for x in rows if x["polarity"]==1]
            return []
        # A specific-object query must still inspect the full slot for single-value conflicts.
        first,unknown=fetch(subject,r1)
        relevant=first if object_ is None or SCHEMA[r1]=="single" else [x for x in first if x["object"]==object_]
        bad=conflicts(relevant,r1)
        if bad:return result("conflict",bad)
        if unknown and SCHEMA[r1]=="single":return result("time_unspecified",first+unknown)
        first=[x for x in first if object_ is None or x["object"]==object_]
        unknown=[x for x in unknown if object_ is None or x["object"]==object_]
        if unknown:return result("time_unspecified",first+unknown)
        wanted=[x for x in first if x["polarity"]==polarity]
        opposite=[x for x in first if x["polarity"]==-polarity]
        if not wanted:
            # Only an explicit opposite assertion on the named object refutes a premise.
            if object_ is not None and opposite:return result("opposite_premise",opposite)
            return result("missing")
        if SCHEMA[r1]=="unknown" and len({x["object"] for x in wanted})>1 and object_ is None:
            return result("ambiguous_cardinality",wanted)
        if r2 is None:return result("complete",wanted,[(x["claim"],) for x in wanted])
        evidence=[];paths=[];missing=[];conflict_items=[];timed=[]
        for a in wanted:
            seconds,uncertain=fetch(a["object"],r2);bad=conflicts(seconds,r2)
            if bad:
                conflict_items.extend([a]+bad);continue
            if uncertain:
                timed.extend([a]+seconds+uncertain);continue
            positive=[x for x in seconds if x["polarity"]==1]
            if SCHEMA[r2]=="unknown" and len({x["object"] for x in positive})>1:
                return result("ambiguous_cardinality",[a]+positive)
            evidence.append(a)
            if not positive:missing.append(a["object"]);continue
            for b in positive:
                # Positive paths must have prebuilt identity links. Negative first-hop
                # statements are evidence about dislike/nonownership, not positive links.
                if polarity==1 and not self.db.execute("SELECT 1 FROM identity_links WHERE owner=? AND world=? AND src=? AND dst=?",(owner,world,a["claim"],b["claim"])).fetchone():
                    continue
                evidence.append(b);paths.append((a["claim"],b["claim"]))
            if not any(p[0]==a["claim"] for p in paths):missing.append(a["object"])
        if conflict_items:return result("conflict",evidence+conflict_items,paths,missing)
        if timed:return result("time_unspecified",evidence+timed,paths,missing)
        return result("partial" if missing else "complete",evidence,paths,missing)
