"""Detached review signals for minimal change and open-world scope preservation.

Not a semantic grader or application authorization. Never edit proposals,
infer a complement, or automatically approve a claim. Exact scope/value
comparisons only, with optional already-reviewed vocabulary normalization.
"""
from copy import deepcopy
from .claim_view import _date
from .scope_vocabulary import ScopeVocabulary,UnknownScope
from .claim_proposal import _digest
from .claim_proposal_v5 import preview
from .store import encode

def inspect(case,proposal,*,vocabulary):
    if not isinstance(vocabulary,ScopeVocabulary):
        raise TypeError("reviewed vocabulary required")
    before=deepcopy(case["claims"])
    # Revalidate and expand the actual model proposal; do not trust a supplied
    # after-state or mutate the original response.
    status,after,decoded=preview(encode(proposal),case,None)
    known={r["record"]:r for r in before}
    ops=decoded["proposal"].get("edits",[])
    adds=[(i,e["claim"]) for i,e in enumerate(ops) if e["op"]=="add"]
    signals=[]
    def emit(code,**fields):
        signals.append({"code":code,**fields})
    def norm(r):
        try:return vocabulary.normalize(r["topic"],r["conditions"])
        except UnknownScope:return None
    # New terms need explicit review; an unknown value never means "other".
    for i,c in adds:
        if norm(c) is None:
            emit("unmapped_new_scope",edit=i,key=c["key"],topic=c["topic"],conditions=c["conditions"])
    for i,e in enumerate(ops):
        if e["op"]!="close":continue
        old=known[e["record"]]
        scope=norm(old)
        if scope is None:
            emit("unmapped_closed_scope",record=e["record"])
            continue
        for j,c in adds:
            if (old["key"],old["topic"])!=(c["key"],c["topic"]):continue
            if _date(c["from"])!=_date(e["at"]):continue
            new=norm(c)
            # Raw, exact shared dimensions are meaningful even if a new
            # dimension/value has not yet been reviewed. No alias guessing.
            raw_subset=set(old["conditions"].items())<set(c["conditions"].items())
            normalized_subset=new is not None and set(scope.items())<set(new.items())
            if raw_subset or normalized_subset:
                emit("wider_scope_closed_with_narrower_addition",record=e["record"],edit=j,
                     old_scope=old["conditions"],new_scope=c["conditions"])
            same_scope=(old["conditions"]==c["conditions"] or new is not None and scope==new)
            if same_scope and all(old[k]==c[k] for k in ("text","epistemic","until")):
                emit("unchanged_rule_replaced",record=e["record"],edit=j)
    # A diagnostic can request review, never assert semantic correctness.
    return {"status":"review_required" if signals else "no_structural_signal",
            "signals":signals,"proposal_sha256":_digest(proposal),
            "before_sha256":_digest(before),"after_sha256":_digest(after),
            "vocabulary_sha256":_digest(vocabulary.describe()),
            "preview_status":status,"semantic_quality":"not_evaluated",
            "applied":False}
