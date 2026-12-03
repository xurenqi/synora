"""Isolated persistent V5 application candidate, not a production worker.

Uses the existing private Store, immutable observation evidence and revision
ledger. Only trusted reviewer code may construct/bind this adapter. It does
not schedule models, expose tools, or accept caller-supplied provenance.
"""
from __future__ import annotations
from datetime import datetime,timezone
import json
import time
from .claim_proposal import _digest
from .claim_proposal_v5 import decode
from .claim_view import _date,_edit_batch
from .scope_vocabulary import ScopeVocabulary
from .store import Conflict,encode

KIND="state.claims.experimental.v1"
ACTOR="operator:claim-application"
EMPTY={"contract":1,"records":[]}
MAX_RECORDS=256
MAX_STATE_BYTES=262144

class ClaimApplication:
    def __init__(self,spaces,identity,*,target,sources,after_event):
        self.store=spaces._open(identity)
        if (not isinstance(target,str) or not isinstance(sources,(list,tuple)) or not 1<=len(sources)<=16
            or any(not isinstance(s,str) or not s.strip() or len(s)>128 for s in sources)
            or len(set(sources))!=len(sources) or type(after_event) is not int or after_event<0):
            raise ValueError("explicit scoped application policy required")
        self.target=target
        self.sources=tuple(sorted(sources));self.after=after_event
        self.policy=_digest({"identity":identity,"target":target,"sources":self.sources,"after":after_event})
        with self.store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS claim_applications_v1(
                source_seq INTEGER PRIMARY KEY REFERENCES events(seq),
                evidence_id TEXT UNIQUE NOT NULL REFERENCES blocks(id),
                target TEXT NOT NULL REFERENCES blocks(id),
                policy TEXT NOT NULL, base_revision INTEGER NOT NULL,
                base_hash TEXT NOT NULL, evidence_hash TEXT NOT NULL,
                observed_at TEXT NOT NULL, admission_seq INTEGER UNIQUE NOT NULL REFERENCES events(seq),
                review_digest TEXT, receipt TEXT)""")
            self._state(db)

    def _state(self,db):
        block=self.store._block(db.execute("SELECT * FROM blocks WHERE id=?",(self.target,)).fetchone())
        if block["kind"]!=KIND or block["body"]!="" or block["parent"] is not None:
            raise PermissionError("dedicated experimental claim target required")
        attrs=block["attrs"]
        if (set(attrs)!={"contract","records"} or type(attrs["contract"]) is not int or attrs["contract"]!=1
            or not isinstance(attrs["records"],list) or len(attrs["records"])>MAX_RECORDS
            or len(encode(attrs).encode())>MAX_STATE_BYTES):
            raise Conflict("invalid claim state")
        rev=db.execute("SELECT snapshot,actor FROM revisions WHERE block_id=? AND revision=?",
                       (self.target,block["revision"])).fetchone()
        if rev is None or json.loads(rev["snapshot"])!=block:raise Conflict("state snapshot mismatch")
        if block["revision"]==1:
            if attrs!=EMPTY:raise Conflict("empty genesis required")
        else:
            previous=db.execute("""SELECT receipt FROM claim_applications_v1
                WHERE target=? AND json_extract(receipt,'$.status')='applied'
                AND json_extract(receipt,'$.revision')=?""",(self.target,block["revision"])).fetchall()
            if (len(previous)!=1 or rev["actor"]!=ACTOR
                or json.loads(previous[0]["receipt"])["state_sha256"]!=_digest(block)):
                raise Conflict("untracked state revision")
        return block

    def _evidence(self,db,seq):
        event=db.execute("SELECT * FROM events WHERE seq=?",(seq,)).fetchone()
        if event is None or seq<=self.after or event["topic"]!="block.changed" or event["actor"] not in {"external:"+s for s in self.sources}:
            raise PermissionError("approved observation required")
        p=json.loads(event["payload"])
        if not isinstance(p,dict) or set(p)!={"id","revision"} or not isinstance(p["id"],str) or type(p["revision"]) is not int or p["revision"]!=1:
            raise PermissionError("initial observation event required")
        b=self.store._block(db.execute("SELECT * FROM blocks WHERE id=?",(p["id"],)).fetchone())
        rev=db.execute("SELECT actor,snapshot FROM revisions WHERE block_id=? AND revision=1",(b["id"],)).fetchone()
        first=db.execute("""SELECT min(seq) FROM events WHERE topic='block.changed'
            AND actor=? AND json_extract(payload,'$.id')=? AND json_extract(payload,'$.revision')=1""",
            (event["actor"],b["id"])).fetchone()[0]
        if (b["kind"]!="evidence.observation" or b["revision"]!=1 or b["attrs"].get("source")!=event["actor"][9:]
            or rev is None or rev["actor"]!=event["actor"] or json.loads(rev["snapshot"])!=b
            or first!=seq or not b["body"].strip() or len(b["body"].encode())>8192):
            raise PermissionError("invalid original observation")
        return b,datetime.fromtimestamp(event["created"],timezone.utc).isoformat()

    def _row(self,db,seq):
        if type(seq) is not int or seq<1:raise ValueError("persisted event required")
        r=db.execute("SELECT * FROM claim_applications_v1 WHERE source_seq=?",(seq,)).fetchone()
        if r is None or r["target"]!=self.target or r["policy"]!=self.policy:
            raise PermissionError("matching admission required")
        return r

    def admit(self,seq,*,authorize):
        with self.store.transaction() as db:
            return self._admit(db,seq,authorize=authorize)

    def _admit(self,db,seq,*,authorize):
        """Trusted transaction-bound intake; same original admission checks."""
        if type(seq) is not int or seq<1:raise ValueError("persisted event required")
        if authorize() is not True:raise PermissionError("admission denied")
        evidence,at=self._evidence(db,seq)
        old=db.execute("SELECT * FROM claim_applications_v1 WHERE source_seq=?",(seq,)).fetchone()
        if old is not None:
            r=self._row(db,seq)
            return {"source_event":seq,"admission_event":r["admission_seq"],"base_revision":r["base_revision"]}
        b=self._state(db)
        base=_digest(b);eh=_digest(evidence)
        payload={"source_event":seq,"target":self.target,"base_revision":b["revision"],"base_hash":base,
                 "evidence_id":evidence["id"],"evidence_hash":eh,"observed_at":at,"policy":self.policy}
        a=self.store._event(db,"cognition.claim.admitted",payload,ACTOR)
        db.execute("INSERT INTO claim_applications_v1 VALUES(?,?,?,?,?,?,?,?,?,NULL,NULL)",
                   (seq,evidence["id"],self.target,self.policy,b["revision"],base,eh,at,a))
        return {"source_event":seq,"admission_event":a,"base_revision":b["revision"]}

    def _input(self,db,r):
        b=self._state(db)
        if b["revision"]!=r["base_revision"] or _digest(b)!=r["base_hash"]:
            raise Conflict("admitted base is stale")
        evidence,at=self._evidence(db,r["source_seq"])
        if evidence["id"]!=r["evidence_id"] or _digest(evidence)!=r["evidence_hash"] or at!=r["observed_at"]:
            raise Conflict("admitted evidence changed")
        event=db.execute("SELECT * FROM events WHERE seq=?",(r["admission_seq"],)).fetchone()
        expected={"source_event":r["source_seq"],"target":self.target,"base_revision":r["base_revision"],
            "base_hash":r["base_hash"],"evidence_id":r["evidence_id"],"evidence_hash":r["evidence_hash"],
            "observed_at":at,"policy":self.policy}
        if event is None or event["topic"]!="cognition.claim.admitted" or event["actor"]!=ACTOR or json.loads(event["payload"])!=expected:
            raise Conflict("admission receipt mismatch")
        visible=[x for x in b["attrs"]["records"] if x["until"] is None or _date(x["until"])>_date(at)]
        data={"at":at,"observation":evidence["body"],"claims":[{k:x[k] for k in ("record","key","topic","text","epistemic","conditions","from","until")} for x in visible]}
        if len(encode(data).encode())>32768:raise ValueError("input budget exceeded; no silent truncation")
        return b,visible,data

    def input(self,seq,*,authorize):
        with self.store.transaction(write=False) as db:
            if authorize() is not True:raise PermissionError("read denied")
            r=self._row(db,seq)
            if r["receipt"] is not None:raise Conflict("admission already terminal")
            return self._input(db,r)[2]

    def _preview(self,db,r,text):
        b,visible,data=self._input(db,r)
        p=decode(text,observed_at=data["at"],records=visible)
        ops=p["proposal"].get("edits",[])
        revision=b["revision"]+(1 if ops else 0)
        records=b["attrs"]["records"]
        provenance={"source_event":r["source_seq"],"evidence_id":r["evidence_id"],
                    "admission_event":r["admission_seq"],"source_revision":revision}
        if ops:
            records,_=_edit_batch(records,ops,prefix="r"+str(revision),provenance=provenance,
                                   closure_provenance=provenance)
        attrs={"contract":1,"records":records}
        if len(records)>MAX_RECORDS or len(encode(attrs).encode())>MAX_STATE_BYTES:
            raise ValueError("bounded history exhausted; explicit migration required")
        value={"source_event":r["source_seq"],"admission_event":r["admission_seq"],
               "base_revision":b["revision"],"base_hash":r["base_hash"],"evidence_hash":r["evidence_hash"],
               "policy":self.policy,"input_sha256":_digest(data),"proposal":p,"after":attrs,
               "revision":revision,"semantic_quality":"not_evaluated"}
        return {**value,"review_digest":_digest(value)}

    def preview(self,seq,text,*,authorize):
        with self.store.transaction(write=False) as db:
            if authorize() is not True:raise PermissionError("preview denied")
            r=self._row(db,seq)
            if r["receipt"] is not None:raise Conflict("admission already terminal")
            return self._preview(db,r,text)

    def _finish(self,db,r,digest,receipt):
        event=self.store._event(db,"cognition.claim.finished",
            {"source_event":r["source_seq"],"admission_event":r["admission_seq"],**receipt},ACTOR)
        result={**receipt,"finished_event":event}
        db.execute("UPDATE claim_applications_v1 SET review_digest=?,receipt=? WHERE source_seq=?",
                   (digest,encode(result),r["source_seq"]))
        return result

    def apply(self,seq,text,review_digest,*,approved,authorize):
        """Atomic state revision + terminal receipt; approved by trusted reviewer.

        Authorization callback is an application-layer check, not a remote
        revocation synchronization guarantee or a model-provided capability.
        """
        if approved is not True:raise PermissionError("explicit review required")
        with self.store.transaction() as db:
            return self._apply(db,seq,text,review_digest,authorize=authorize)

    def _apply(self,db,seq,text,review_digest,*,authorize,native_call=None):
        """Trusted transaction-bound application; no model-supplied call binding."""
        if authorize() is not True:raise PermissionError("apply denied")
        r=self._row(db,seq)
        binding={"native_call":native_call} if native_call is not None else {}
        # Bind retry to the actual text as well as the review digest.
        exact=_digest({"text":text,"review_digest":review_digest,**({"native_call":native_call} if native_call is not None else {})})
        if r["receipt"] is not None:
            if r["review_digest"]!=exact:raise Conflict("terminal request differs")
            return json.loads(r["receipt"])
        p=self._preview(db,r,text)
        if p["review_digest"]!=review_digest:raise Conflict("exact approved preview required")
        if authorize() is not True:raise PermissionError("apply revoked")
        if p["revision"]==r["base_revision"]:
            return self._finish(db,r,exact,{"status":"no_change","revision":p["revision"],"state_sha256":r["base_hash"],**binding})
        db.execute("UPDATE blocks SET attrs=?,revision=revision+1,updated=? WHERE id=? AND revision=?",
                   (encode(p["after"]),time.time(),self.target,r["base_revision"]))
        b=self.store._block(db.execute("SELECT * FROM blocks WHERE id=?",(self.target,)).fetchone())
        self.store._revision(db,b,ACTOR)
        return self._finish(db,r,exact,{"status":"applied","revision":b["revision"],"state_sha256":_digest(b),**binding})

    def revoke(self,seq,*,authorize):
        with self.store.transaction() as db:
            if authorize() is not True:raise PermissionError("revoke denied")
            r=self._row(db,seq)
            if r["receipt"] is not None:return json.loads(r["receipt"])
            return self._finish(db,r,None,{"status":"revoked","revision":r["base_revision"]})

    def select(self,*,vocabulary,topics,at,contexts,authorize,limit=32):
        if not isinstance(vocabulary,ScopeVocabulary):raise TypeError("reviewed vocabulary required")
        with self.store.transaction(write=False) as db:
            if authorize() is not True:raise PermissionError("read denied")
            b=self._state(db)
            return {**vocabulary.select(b["attrs"]["records"],topics=topics,at=at,contexts=contexts,limit=limit),
                    "revision":b["revision"]}
