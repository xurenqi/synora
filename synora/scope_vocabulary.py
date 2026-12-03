"""Reviewer-controlled scoped condition vocabulary for detached claims.

Exact aliases only; no fuzzy matching, inference, authority, or writes.
A missing dimension, an explicit unknown value, and a general default are
different things. Unknown mappings block selection for affected logical keys.
"""
from copy import deepcopy
from .claim_view import _name,_date,select_records

class UnknownScope(ValueError):
    pass

class ScopeVocabulary:
    def __init__(self,spec):
        # topic -> dimension -> {"aliases":[...], "values":{canonical:[aliases]}}
        if not isinstance(spec,dict) or len(spec)>32:raise ValueError("bounded topic vocabulary")
        self._spec=deepcopy(spec);self._index={}
        def insert(index,name,value):
            _name(name)
            if name in index and index[name]!=value:raise ValueError("ambiguous explicit alias")
            index[name]=value
        for topic,dims in self._spec.items():
            _name(topic)
            if not isinstance(dims,dict) or len(dims)>32:raise ValueError("bounded dimensions")
            dim_index={};value_index={}
            for dim,rule in dims.items():
                _name(dim)
                if not isinstance(rule,dict) or set(rule)!={"aliases","values"}:
                    raise ValueError("exact dimension rule required")
                aliases,values=rule["aliases"],rule["values"]
                if not isinstance(aliases,list) or len(aliases)>64 or not isinstance(values,dict) or not 1<=len(values)<=128:
                    raise ValueError("bounded aliases and values")
                for alias in [dim,*aliases]:insert(dim_index,alias,dim)
                val_index={}
                for value,aliases in values.items():
                    _name(value)
                    if not isinstance(aliases,list) or len(aliases)>64:raise ValueError("bounded value aliases")
                    for alias in [value,*aliases]:insert(val_index,alias,value)
                value_index[dim]=val_index
            self._index[topic]=(dim_index,value_index)
    def normalize(self,topic,scope):
        _name(topic)
        if not isinstance(scope,dict) or len(scope)>8:raise ValueError("bounded explicit scope")
        dims,values=self._index.get(topic,({},{}))
        out={}
        for k,v in scope.items():
            _name(k);_name(v)
            if k not in dims or v not in values[dims[k]]:
                raise UnknownScope("unmapped scope dimension or value")
            dim=dims[k];value=values[dim][v]
            if dim in out and out[dim]!=value:raise UnknownScope("contradictory scope aliases")
            out[dim]=value
        return out
    def describe(self):
        return deepcopy(self._spec)
    def select(self,records,*,topics,at,contexts,limit=32):
        """Explicit contexts per topic. Report blocked keys, never widen them.

        Active records with unmapped scope block their entire logical key;
        unknown query context blocks the topic. Normalized records are copies.
        A missing context dimension is not a known nonmatching value:
        if an override might match, withhold the key pending clarification.
        """
        if not isinstance(topics,(list,tuple)) or not topics or len(topics)>32:
            raise ValueError("explicit topics required")
        topics=set(_name(t) for t in topics)
        if not isinstance(contexts,dict) or set(contexts)!=topics:
            raise ValueError("explicit context per requested topic required")
        if type(limit) is not int or not 1<=limit<=128:raise ValueError("bounded limit required")
        when=_date(at)
        blocked=[];chosen=[];conflicts=[]
        for topic in sorted(topics):
            try:ctx=self.normalize(topic,contexts[topic])
            except UnknownScope:
                blocked.append({"topic":topic,"key":None,"reason":"unknown_context"})
                continue
            groups={}
            for r in records:
                if r["topic"]!=topic or _date(r["from"])>when or (r["until"] and when>=_date(r["until"])):continue
                groups.setdefault(r["key"],[]).append(r)
            for key,group in sorted(groups.items()):
                normalized=[];unknown=False;possible=[]
                for r in group:
                    try:scope=self.normalize(topic,r["conditions"])
                    except UnknownScope:unknown=True;break
                    copy=deepcopy(r);copy["conditions"]=scope;normalized.append(copy)
                    # Known mismatches rule out a candidate. Unknown dimensions
                    # on a possible override do not make the default certain.
                    if all(k not in ctx or ctx[k]==v for k,v in scope.items()) and any(k not in ctx for k in scope):
                        possible.append(copy)
                if unknown:
                    blocked.append({"topic":topic,"key":key,"reason":"unmapped_claim_scope"})
                    continue
                matches=[r for r in normalized if all(ctx.get(k)==v for k,v in r["conditions"].items())]
                best=[r for r in matches if not any(set(r["conditions"].items())<set(other["conditions"].items()) for other in matches)]
                if possible and (len(best)!=1 or any(not set(r["conditions"].items())<set(best[0]["conditions"].items()) for r in possible)):
                    blocked.append({"topic":topic,"key":key,"reason":"incomplete_context"})
                    continue
                result=select_records(normalized,topics=[topic],at=at,context=ctx)
                chosen.extend(result["claims"]);conflicts.extend(result["conflicts"])
        return {"claims":deepcopy(chosen[:limit]),"conflicts":conflicts,"blocked":blocked,
                "omitted":max(0,len(chosen)-limit),"semantic_relevance":"not_evaluated",
                "scope_status":"incomplete" if blocked or conflicts or len(chosen)>limit else "resolved"}
