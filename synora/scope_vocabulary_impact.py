"""Detached impact-aware vocabulary extension for experimental claim stores.

Scan every experimental claim target in one private Store snapshot.
No model calls, semantic inference, claim rewrites or production registration.
A conservative structural impact report, not an exhaustive NLP retrieval proof.
"""
from itertools import combinations
from .claim_application import KIND,ACTOR,EMPTY,MAX_RECORDS,MAX_STATE_BYTES
from .claim_view import _date,_claim
from .scope_vocabulary import ScopeVocabulary,UnknownScope
from .scope_vocabulary_store import VocabularyStore,_authorize
from .claim_proposal import _digest
from .store import Conflict,encode
import json

CONTRACT="vocabulary-impact-v1"
IMPACT_TOPIC="cognition.vocabulary.impact_reviewed"
MAX_TARGETS=32
MAX_TOTAL_RECORDS=2048
MAX_IMPACT_BYTES=1048576

def _scope(v,r):
    try:return v.normalize(r["topic"],r["conditions"])
    except UnknownScope:return None

def _overlap(a,b):
    x,y=_date(a["from"]),_date(b["from"])
    return (a["until"] is None or y<_date(a["until"])) and (b["until"] is None or x<_date(b["until"]))

def _relation(a,b):
    if a is None or b is None:return "unmapped"
    x,y=set(a.items()),set(b.items())
    if any(k in b and b[k]!=v for k,v in a.items()):return "disjoint"
    if x==y:return "equal"
    if x<y:return "narrower_second"
    if y<x:return "narrower_first"
    return "incomparable"

def _impact(records,old,new):
    changes=[];relationships=[];blocks=[]
    groups={}
    for r in records:
        a,b=_scope(old,r),_scope(new,r)
        if a!=b:
            changes.append({"record":r["record"],"before":a,"after":b})
        groups.setdefault((r["topic"],r["key"]),[]).append((r,a,b))
    for group in groups.values():
        for (r,a,b),(s,c,d) in combinations(group,2):
            if not _overlap(r,s):continue
            prior,after=_relation(a,c),_relation(b,d)
            if prior==after:continue
            item={"records":[r["record"],s["record"]],"before":prior,"after":after}
            relationships.append(item)
            if after=="equal":blocks.append({"code":"new_normalized_scope_overlap",**item})
    return {"mapping_changes":changes,"relationship_changes":relationships,"hard_blocks":blocks}

class VocabularyImpactReview:
    def __init__(self,vocabulary):
        if not isinstance(vocabulary,VocabularyStore):raise TypeError("trusted vocabulary store required")
        self.v=vocabulary
        self.store=vocabulary.store

    def _states(self,db):
        rows=db.execute("SELECT * FROM blocks WHERE kind=? ORDER BY id LIMIT ?",(KIND,MAX_TARGETS+1)).fetchall()
        if len(rows)>MAX_TARGETS:raise Conflict("claim target budget exceeded; no partial scan")
        out=[];count=0
        for row in rows:
            b=self.store._block(row);attrs=b["attrs"]
            if (b["body"]!="" or b["parent"] is not None or set(attrs)!={"contract","records"}
                or type(attrs["contract"]) is not int or attrs["contract"]!=1
                or not isinstance(attrs["records"],list) or len(attrs["records"])>MAX_RECORDS
                or len(encode(attrs).encode())>MAX_STATE_BYTES):
                raise Conflict("invalid claim target")
            rev=db.execute("SELECT snapshot,actor FROM revisions WHERE block_id=? AND revision=?",
                           (b["id"],b["revision"])).fetchone()
            if rev is None or json.loads(rev["snapshot"])!=b:raise Conflict("claim snapshot mismatch")
            if b["revision"]==1:
                if attrs!=EMPTY:raise Conflict("nonempty claim genesis")
            else:
                receipts=db.execute("""SELECT receipt FROM claim_applications_v1 WHERE target=?
                 AND json_extract(receipt,'$.status')='applied' AND json_extract(receipt,'$.revision')=?""",
                 (b["id"],b["revision"])).fetchall()
                if len(receipts)!=1 or rev["actor"]!=ACTOR or json.loads(receipts[0]["receipt"])["state_sha256"]!=_digest(b):
                    raise Conflict("untracked claim state")
            count+=len(attrs["records"])
            if count>MAX_TOTAL_RECORDS:raise Conflict("claim scan budget exceeded; no partial scan")
            seen=set()
            for r in attrs["records"]:
                _claim({k:r[k] for k in ("key","topic","text","epistemic","conditions","from","until")})
                if not isinstance(r["record"],str) or r["record"] in seen:raise Conflict("invalid claim record identity")
                seen.add(r["record"])
            out.append(b)
        return out

    def _prepare(self,db,spec,*,reviewer,evidence):
        h=self.v._load(db)
        proposal=h.preview(spec,reviewer=reviewer,evidence=evidence)
        old=h.vocabulary();new=ScopeVocabulary(proposal["snapshot"]["spec"])
        states=self._states(db)
        targets=[]
        for b in states:
            impact=_impact(b["attrs"]["records"],old,new)
            targets.append({"target":b["id"],"revision":b["revision"],"state_sha256":_digest(b),**impact})
        value={"contract":CONTRACT,"identity":self.v.identity,"vocabulary_head":h.head(),
               "proposal":proposal,"targets":targets,"semantic_quality":"not_evaluated"}
        if len(encode(value).encode("utf-8"))>MAX_IMPACT_BYTES:
            raise Conflict("impact report budget exceeded; no partial scan")
        return h,value,_digest(value)

    def preview(self,spec,*,reviewer,evidence,authorize):
        with self.store.transaction(write=False) as db:
            _authorize(authorize)
            _,value,digest=self._prepare(db,spec,reviewer=reviewer,evidence=evidence)
            return {"review":value,"review_digest":digest,"applied":False}

    @staticmethod
    def _approved_preview(preview,digest):
        if not isinstance(preview,dict) or set(preview)!={"review","review_digest","applied"} or preview["applied"] is not False:
            raise ValueError("exact impact preview required")
        supplied=preview["review"]
        if digest!=preview["review_digest"] or _digest(supplied)!=digest:
            raise Conflict("impact approval digest differs")
        return supplied

    def _commit_prepared(self,db,supplied,digest,prepared,*,authorize,verified_discovery=None):
        """Shared trusted write path. Caller must prepare on this transaction.

        Optional verified_discovery is constructed by the trusted discovery
        adapter after checking the exact source and result, never by a model.
        """
        h,value,actual=prepared
        if value!=supplied or actual!=digest:raise Conflict("stale vocabulary or claim impact preview")
        if any(t["hard_blocks"] for t in value["targets"]):raise Conflict("new normalized scope overlap")
        old=h.head()
        vp=value["proposal"]
        result=h.commit(vp,vp["review_digest"],approved=True,authorize=authorize)
        _authorize(authorize)
        snapshot=result["snapshot"];event=self.v._insert(db,snapshot)
        changed=db.execute("""UPDATE scope_vocabulary_head_v1 SET revision=?,head_sha256=?
                WHERE singleton=1 AND identity=? AND head_sha256=?""",
                (snapshot["revision"],h.head(),self.v.identity,old)).rowcount
        if changed!=1:raise Conflict("stale vocabulary head")
        payload={"identity":self.v.identity,"review_digest":digest,
            "vocabulary_event":event,"head_sha256":h.head(),"review":value}
        if verified_discovery is not None:
            payload["verified_discovery"]=verified_discovery
        audit=self.store._event(db,IMPACT_TOPIC,payload,"operator:vocabulary-impact")
        return {**result,"event":event,"impact_event":audit,"review_digest":digest}

    def commit(self,preview,digest,*,approved,authorize):
        if approved is not True:raise PermissionError("explicit impact approval required")
        with self.store.transaction() as db:
            _authorize(authorize)
            supplied=self._approved_preview(preview,digest)
            p=supplied["proposal"]["snapshot"]
            prepared=self._prepare(db,p["spec"],reviewer=p["change"]["reviewer"],evidence=p["change"]["evidence"])
            return self._commit_prepared(db,supplied,digest,prepared,authorize=authorize)
