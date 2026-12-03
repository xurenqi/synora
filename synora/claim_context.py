"""Experimental read-only scoped claim context for trusted reply callers.

Uses the existing claim and vocabulary stores in one snapshot. No natural
language routing, new memory table, model tool, implicit consent or live
chat registration. The caller supplies the exact topic, conditions and time.
"""
from .claim_application import ClaimApplication
from .scope_vocabulary_store import VocabularyStore,_authorize
from .store import Conflict,encode
from .claim_view import _name

MAX_BYTES=8192
FIELDS=("key","topic","text","epistemic","conditions","from","until")

class ScopedClaimContext:
    def __init__(self,application,vocabulary):
        if not isinstance(application,ClaimApplication) or not isinstance(vocabulary,VocabularyStore):
            raise TypeError("trusted application and vocabulary required")
        if application.store.path.resolve()!=vocabulary.store.path.resolve():
            raise PermissionError("same private cognitive store required")
        self.app=application;self.v=vocabulary;self.store=application.store

    def _read(self,db,*,topics,at,contexts,authorize,limit=32,max_bytes=MAX_BYTES,keys=None):
        """Trusted caller's existing private-store transaction only."""
        _authorize(authorize)
        if type(max_bytes) is not int or not 1<=max_bytes<=MAX_BYTES:
            raise ValueError("bounded context budget required")
        block=self.app._state(db)
        h=self.v._load(db)
        records=block["attrs"]["records"]
        if keys is not None:
            if not isinstance(keys,(list,tuple)) or not 1<=len(keys)<=32:
                raise ValueError("bounded explicit logical keys required")
            if len(set(_name(k) for k in keys))!=len(keys):
                raise ValueError("unique logical keys required")
            records=[r for r in records if r["key"] in keys]
        r=h.vocabulary().select(records,topics=topics,at=at,
                                contexts=contexts,limit=limit)
        # Supply only applicable claim fields; no source IDs, native response,
        # unrelated records, or historical alternatives in model context.
        # Keep attribution and explicit unresolved keys instead of guessing.
        result={"id":block["id"],"revision":block["revision"],
                "kind":"experimental-scoped-claims",
                "vocabulary_revision":h.current()["revision"],"vocabulary_head":h.head(),
                "as_of":at,"claims":[{k:x[k] for k in FIELDS} for x in r["claims"]],
                "blocked":r["blocked"],"conflicts":[{"key":x["key"]} for x in r["conflicts"]],
                "omitted":r["omitted"],"scope_status":r["scope_status"],
                "semantic_relevance":"not_evaluated"}
        if len(encode(result).encode("utf-8"))>max_bytes:
            raise Conflict("scoped context budget exceeded; no silent truncation")
        _authorize(authorize)
        return result

    def read(self,*,topics,at,contexts,authorize,limit=32,max_bytes=MAX_BYTES,keys=None):
        with self.store.transaction(write=False) as db:
            return self._read(db,topics=topics,at=at,contexts=contexts,
                              authorize=authorize,limit=limit,max_bytes=max_bytes,keys=keys)
