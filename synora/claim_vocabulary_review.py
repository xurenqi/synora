"""Detached vocabulary-bound native claim review adapter.

Trusted operator only. Existing native inference/ledger and application
transactions are reused. This adapter is not a mandatory production gate;
legacy trusted adapters remain unchanged. No new model tools or permissions.
"""
import json
from .claim_native_application import NativeApplication
from .scope_vocabulary_store import VocabularyStore
from .scope_vocabulary import UnknownScope
from .claim_change_review import inspect
from .claim_proposal import _digest
from .claim_view import _date
from .store import Conflict

CONTRACT="vocabulary-bound-native-review-v1"

def _check_after(before,after,ops,vocabulary,at):
    """Check affected logical keys, not unrelated or already-expired history.

    Exact normalized equal scopes with overlapping intervals must not
    coexist. Incomparable scopes retain existing retrieval conflict
    semantics. Unknown terms are not automatically guessed or rewritten.
    """
    known={r["record"]:r for r in before}
    touched=set()
    for e in ops:
        r=e["claim"] if e["op"]=="add" else known[e["record"]]
        touched.add((r["topic"],r["key"]))
    when=_date(at)
    groups={};blocks=[]
    for r in after:
        logical=(r["topic"],r["key"])
        if logical not in touched:continue
        end=_date(r["until"]) if r["until"] else None
        if end is not None and end<=when:continue
        try:scope=vocabulary.normalize(r["topic"],r["conditions"])
        except UnknownScope:
            blocks.append({"code":"unmapped_claim_scope","record":r["record"]})
            continue
        start=max(when,_date(r["from"]))
        group=groups.setdefault((logical,tuple(sorted(scope.items()))),[])
        for prior,a,b in group:
            if (b is None or start<b) and (end is None or a<end):
                blocks.append({"code":"normalized_scope_overlap","records":[prior,r["record"]]})
                break
        group.append((r["record"],start,end))
    return blocks

class VocabularyNativeReview:
    def __init__(self,native,vocabulary):
        if not isinstance(native,NativeApplication) or not isinstance(vocabulary,VocabularyStore):
            raise TypeError("trusted native application and vocabulary store required")
        if native.store.path.resolve()!=vocabulary.store.path.resolve():
            raise PermissionError("same private cognitive store required")
        self.native=native
        self.app=native.app
        self.vocabulary=vocabulary
        self.store=native.store

    def _review(self,db,row):
        h=self.vocabulary._load(db)
        snapshot=h.current()
        text,binding,p,native_digest=self.native._review(db,row)
        base,visible,data=self.app._input(db,row)
        proposal=json.loads(text)
        v=h.vocabulary()
        risk=inspect({"at":data["at"],"message":data["observation"],"claims":visible},
                     proposal,vocabulary=v)
        blocks=_check_after(base["attrs"]["records"],p["after"]["records"],
                            p["proposal"]["proposal"].get("edits",[]),v,data["at"])
        review={"contract":CONTRACT,"identity":snapshot["scope"],
                "vocabulary_revision":snapshot["revision"],"vocabulary_head":h.head(),
                "native_review_digest":native_digest,"application_review_digest":p["review_digest"],
                "risk":risk,"hard_blocks":blocks}
        return text,binding,p,review,_digest(review)

    def preview(self,seq,*,authorize):
        with self.store.transaction(write=False) as db:
            if authorize() is not True:raise PermissionError("review denied")
            row=self.app._row(db,seq)
            _,binding,p,review,digest=self._review(db,row)
            return {**p,"native_call":binding,"vocabulary_review":review,
                    "vocabulary_review_digest":digest}

    def _retry(self,db,row,seq,digest,authorize):
        text,binding=self.native._result(db,row)
        receipt=json.loads(row["receipt"])
        prior=receipt.get("native_call")
        if not isinstance(prior,dict):raise Conflict("bound terminal receipt required")
        v=prior.get("vocabulary_review")
        if not isinstance(v,dict) or set(v)!={"review","review_digest","semantic_approved"}:
            raise Conflict("vocabulary-bound terminal receipt required")
        review=v["review"]
        if (not isinstance(review,dict) or review.get("contract")!=CONTRACT
            or v["review_digest"]!=digest or _digest(review)!=digest
            or v["semantic_approved"] is not True or review["hard_blocks"]):
            raise Conflict("terminal vocabulary approval differs")
        # A later vocabulary extension never changes the meaning of a prior
        # terminal receipt. Verify the historical version, not today's head.
        h=self.vocabulary._load(db)
        history=h.export()
        rev=review["vocabulary_revision"]
        if (review["identity"]!=h.current()["scope"] or type(rev) is not int
            or not 1<=rev<=len(history) or _digest(history[rev-1])!=review["vocabulary_head"]):
            raise Conflict("historical vocabulary version differs")
        if prior!={**binding,"native_review_digest":review["native_review_digest"],
                  "application_review_digest":review["application_review_digest"],
                  "vocabulary_review":v}:
            raise Conflict("terminal native result differs")
        return self.app._apply(db,seq,text,review["application_review_digest"],
                               authorize=authorize,native_call=prior)

    def apply(self,seq,review_digest,*,approved,authorize):
        """Explicit trusted semantic approval, not a structural auto-pass."""
        if approved is not True:raise PermissionError("explicit semantic approval required")
        with self.store.transaction() as db:
            return self._apply(db,seq,review_digest,authorize=authorize)

    def _apply(self,db,seq,review_digest,*,authorize):
        """Trusted transaction-bound review; public entry requires explicit approval."""
        if authorize() is not True:raise PermissionError("apply denied")
        row=self.app._row(db,seq)
        if row["receipt"] is not None:
            return self._retry(db,row,seq,review_digest,authorize)
        text,binding,p,review,digest=self._review(db,row)
        if digest!=review_digest:raise Conflict("exact current vocabulary review required")
        if review["hard_blocks"]:raise Conflict("unresolved vocabulary scope or overlap")
        bound={**binding,"native_review_digest":review["native_review_digest"],
               "application_review_digest":p["review_digest"],
               "vocabulary_review":{"review":review,"review_digest":digest,"semantic_approved":True}}
        return self.app._apply(db,seq,text,p["review_digest"],authorize=authorize,native_call=bound)
