"""Detached, additive versions of a reviewed ScopeVocabulary.

No database, model, identity grant or automatic alias inference. A trusted
caller owns this in-memory history and must pin exported heads externally.
Hashes bind data, not authority. Canonical deletion/remapping is deliberately
outside this prototype; it needs a separate migration and impact review.
"""
from copy import deepcopy
from .scope_vocabulary import ScopeVocabulary
from .claim_proposal import _digest
from .store import Conflict

def _text(value,limit):
    if not isinstance(value,str) or not value.strip() or len(value.encode("utf-8"))>limit:
        raise ValueError("bounded explicit review text required")
    return value

def _spec(value):
    spec=ScopeVocabulary(value).describe()
    for dims in spec.values():
        for dim,rule in dims.items():
            aliases=rule["aliases"]
            if len(set(aliases))!=len(aliases) or dim in aliases:
                raise ValueError("duplicate dimension alias")
            rule["aliases"]=sorted(aliases)
            for canonical,aliases in rule["values"].items():
                if len(set(aliases))!=len(aliases) or canonical in aliases:
                    raise ValueError("duplicate value alias")
                rule["values"][canonical]=sorted(aliases)
    return spec

def _symbols(spec):
    """Exact names scoped by topic and canonical dimension/value."""
    out=set()
    for topic,dims in spec.items():
        out.add(("topic",topic))
        for dim,r in dims.items():
            out.add(("dimension",topic,dim))
            out.update(("dimension_alias",topic,dim,a) for a in r["aliases"])
            for value,aliases in r["values"].items():
                out.add(("value",topic,dim,value))
                out.update(("value_alias",topic,dim,value,a) for a in aliases)
    return out

def _extension(old,new):
    a,b=_symbols(old),_symbols(new)
    if not a<=b:raise Conflict("existing vocabulary cannot be removed or remapped")
    if a==b:raise Conflict("no vocabulary extension")
    return [list(x) for x in sorted(b-a)]

def _genesis(scope,spec):
    return {"scope":_text(scope,128),"revision":1,"parent_sha256":None,
            "spec":_spec(spec),"change":None}

def _prepare(base,proposed,*,reviewer,evidence):
    spec=_spec(proposed)
    additions=_extension(base["spec"],spec)
    return {"scope":base["scope"],"revision":base["revision"]+1,
            "parent_sha256":_digest(base),"spec":spec,
            "change":{"reviewer":_text(reviewer,128),"evidence":_text(evidence,2048),
                      "additions":additions}}

class VocabularyHistory:
    """Version-bound data preparation; never a production authority.

    All new names and aliases are reviewed additions. An old vocabulary
    remains available exactly as it was. Changes in the observation domain
    cannot imply that an alias is true merely because a model proposed it.
    """
    def __init__(self,scope,spec):
        self._history=[_genesis(scope,spec)]

    def current(self):
        return deepcopy(self._history[-1])

    def head(self):
        return _digest(self._history[-1])

    def export(self):
        return deepcopy(self._history)

    def vocabulary(self,revision=None):
        if revision is None:revision=len(self._history)
        if type(revision) is not int or not 1<=revision<=len(self._history):
            raise ValueError("known vocabulary revision required")
        return ScopeVocabulary(self._history[revision-1]["spec"])

    def preview(self,spec,*,reviewer,evidence):
        prepared=_prepare(self._history[-1],spec,reviewer=reviewer,evidence=evidence)
        return {"snapshot":prepared,"review_digest":_digest(prepared),
                "applied":False,"semantic_quality":"not_evaluated"}

    def commit(self,review,review_digest,*,approved,authorize):
        if approved is not True or not callable(authorize) or authorize() is not True:
            raise PermissionError("explicit trusted vocabulary approval required")
        if not isinstance(review,dict) or set(review)!={"snapshot","review_digest","applied","semantic_quality"}:
            raise ValueError("exact preview required")
        if review["applied"] is not False or review["semantic_quality"]!="not_evaluated":
            raise ValueError("detached preview required")
        if review_digest!=review["review_digest"]:
            raise Conflict("approval digest mismatch")
        if len(self._history)>=1024:raise Conflict("bounded history exhausted")
        supplied=review["snapshot"]
        if not isinstance(supplied,dict) or supplied.get("parent_sha256")!=self.head():
            raise Conflict("stale or foreign vocabulary preview")
        change=supplied["change"]
        expected=self.preview(supplied["spec"],reviewer=change["reviewer"],evidence=change["evidence"])
        if expected!=review:raise Conflict("exact vocabulary preview digest required")
        self._history.append(deepcopy(expected["snapshot"]))
        return {"snapshot":self.current(),"head_sha256":self.head(),"applied":True}

    @classmethod
    def reopen(cls,history,*,expected_scope,expected_genesis_sha256,expected_head_sha256):
        """Verify an exported chain against externally trusted pins.

        This does not establish who approved the chain; the pins must be
        supplied by trusted storage, not the model or the exported file.
        """
        if not isinstance(history,list) or not 1<=len(history)<=1024:
            raise ValueError("bounded history required")
        g=history[0]
        result=cls(expected_scope,g["spec"])
        if result.current()!=g or result.head()!=expected_genesis_sha256:
            raise Conflict("genesis mismatch")
        for s in history[1:]:
            c=s["change"]
            expected=_prepare(result._history[-1],s["spec"],reviewer=c["reviewer"],evidence=c["evidence"])
            if expected!=s:raise Conflict("history revision or lineage mismatch")
            result._history.append(deepcopy(expected))
        if result.head()!=expected_head_sha256:raise Conflict("history head mismatch")
        return result
