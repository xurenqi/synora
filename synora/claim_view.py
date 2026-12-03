"""Experimental claim view, detached from production storage.

Trusted reviewer supplies explicit edits and scope, never raw model IDs.
Source revision links come from the existing audit ledger. An admitted
observation is evidence of the supplied input, not proof of a claim.
No automatic extraction, inference, storage writes or tool registration.
"""
from __future__ import annotations
from copy import deepcopy
from datetime import datetime
import re

from .store import Conflict

_ID=re.compile(r"[a-z][a-z0-9_.-]{0,63}")
_FIELDS={"key","text","epistemic","topic","conditions","from","until"}
_EPISTEMIC={"stated","reported","inferred"}

def _date(value):
    if not isinstance(value,str):raise ValueError("timestamp required")
    t=datetime.fromisoformat(value)
    if t.tzinfo is None or t.utcoffset() is None:raise ValueError("offset-aware timestamp required")
    return t

def _name(value):
    if not isinstance(value,str) or not _ID.fullmatch(value):raise ValueError("bounded identifier required")
    return value

def _claim(value):
    if not isinstance(value,dict) or set(value)!=_FIELDS:raise ValueError("exact claim fields required")
    _name(value["key"]);_name(value["topic"])
    text=value["text"]
    if not isinstance(text,str) or not text.strip() or len(text.encode("utf-8"))>4096:
        raise ValueError("bounded claim text required")
    if value["epistemic"] not in _EPISTEMIC:raise ValueError("attribution required")
    c=value["conditions"]
    if not isinstance(c,dict) or len(c)>8:raise ValueError("explicit conditions required")
    for k,v in c.items():_name(k);_name(v)
    start=_date(value["from"]);end=_date(value["until"]) if value["until"] is not None else None
    if end is not None and end<=start:raise ValueError("invalid effective interval")
    return deepcopy(value)

def _edit_batch(records,edits,*,prefix,provenance,closure_provenance):
    """Pure atomic patch effects; caller owns provenance and authorization."""
    if not isinstance(edits,list) or not 1<=len(edits)<=32:
        raise ValueError("bounded explicit review edits required")
    items=deepcopy(records);changes=[]
    for e in edits:
        if not isinstance(e,dict):raise ValueError("edit object required")
        op=e.get("op")
        if op=="add":
            if set(e)!={"op","claim"}:raise ValueError("invalid add fields")
            c=_claim(e["claim"])
            record={**c,"record":prefix+"."+str(len(changes)+1),**provenance,"closed_by":None}
            # Exact duplicates / overlapping same-key same-scope intervals
            # are not resolved by recency or an arbitrary winner.
            for old in items:
                if old["key"]!=c["key"]:continue
                if old["topic"]!=c["topic"]:raise Conflict("logical key topic must remain stable")
                if old["conditions"]!=c["conditions"]:continue
                a,b=_date(old["from"]),_date(old["until"]) if old["until"] else None
                x,y=_date(c["from"]),_date(c["until"]) if c["until"] else None
                if (b is None or x<b) and (y is None or a<y):
                    raise Conflict("overlapping same-scope claim requires explicit closure")
            items.append(record);changes.append({"op":"add","record":record["record"]})
        elif op=="close":
            if set(e)!={"op","record","at"}:raise ValueError("invalid close fields")
            matches=[x for x in items if x["record"]==e["record"]]
            if len(matches)!=1:raise Conflict("existing record required")
            old=matches[0];end=_date(e["at"])
            if old["closed_by"] is not None or end<=_date(old["from"]) or (old["until"] and end>=_date(old["until"])):
                raise Conflict("closure must shorten the effective interval")
            previous_end=old["until"]
            old["until"]=e["at"];old["closed_by"]={**closure_provenance,"previous_until":previous_end}
            changes.append({"op":"close","record":old["record"],"previous_until":previous_end,"until":e["at"]})
        else:raise ValueError("unknown review operation")
    return items,changes

def select_records(records,*,topics,at,context=None,limit=32):
    """Pure selection over supplied reviewed or experimental records.

    No authority or semantic classification is established here.
    """
    if not isinstance(topics,(list,tuple)) or not topics or len(topics)>32:
        raise ValueError("explicit topics required")
    topics=set(_name(t) for t in topics)
    if type(limit) is not int or not 1<=limit<=128:raise ValueError("bounded limit required")
    when=_date(at);context={} if context is None else context
    if not isinstance(context,dict) or len(context)>8:raise ValueError("bounded context required")
    for k,v in context.items():_name(k);_name(v)
    groups={}
    for r in records:
        if r["topic"] not in topics or _date(r["from"])>when or (r["until"] and when>=_date(r["until"])):continue
        if any(context.get(k)!=v for k,v in r["conditions"].items()):continue
        groups.setdefault(r["key"],[]).append(r)
    chosen=[];conflicts=[]
    for key,rows in sorted(groups.items()):
        best=[r for r in rows if not any(set(r["conditions"].items())<set(other["conditions"].items()) for other in rows)]
        if len(best)==1:chosen.append(best[0])
        else:conflicts.append({"key":key,"records":[r["record"] for r in best]})
    return {"claims":deepcopy(chosen[:limit]),"conflicts":conflicts,
            "omitted":max(0,len(chosen)-limit),"semantic_relevance":"not_evaluated"}

class ClaimView:
    """In-memory reviewed projection of a single state's ordered revision history.

    The audit result is supplied by trusted operator code in the same scope.
    It is not a capability token. Only linked, structurally clean applied
    revisions may introduce reviewed claims. Gaps must be handled explicitly;
    this prototype cannot project reset or unlinked revisions automatically.
    """
    def __init__(self,audit):
        if audit.get("history_truncated") is not False or audit.get("current_revision",0)<1:
            raise ValueError("complete audited history required")
        rows=audit["revisions"]
        if [r["revision"] for r in rows]!=list(range(1,audit["current_revision"]+1)):
            raise ValueError("complete ordered revision sequence required")
        if rows[0]["body_bytes"]!=0 or rows[0]["attrs_bytes"]!=2 or rows[0]["review_signals"]:
            raise Conflict("empty audited initial state required; review migration separately")
        self._sources=deepcopy(rows)
        self._revision=1
        self._items=[]
        self._changes=[]
    @property
    def revision(self):return self._revision

    def apply(self,revision,edits):
        """One atomic reviewed edit batch, preserving every old record.

        Replace/exclude only named records; a new record must specify its
        own effective interval and conditions. No overwrite of other claims.
        Same logical key may coexist across distinct scopes/time intervals.
        Explicit exclusion ends an interval; no physical deletion.
        """
        if type(revision) is not int or revision!=self._revision+1 or revision>len(self._sources):
            raise Conflict("next audited revision required")
        source=self._sources[revision-1]
        if source["lineage"]!="observation_linked" or any(s!="model_reference_differs_from_admission" for s in source["review_signals"]):
            raise Conflict("reviewed applied observation lineage required")
        items,changes=_edit_batch(self._items,edits,prefix=f"r{revision}",
            provenance={"source_revision":revision,"feedback_event":source["feedback_event"]},
            closure_provenance={"revision":revision,"feedback_event":source["feedback_event"]})
        self._items=items;self._revision=revision
        self._changes.append({"revision":revision,"edits":changes})

    def history(self):
        return {"revision":self._revision,"records":deepcopy(self._items),"changes":deepcopy(self._changes)}

    def select(self,*,topics,at,context=None,limit=32):
        """Explicit topic and condition selection, not natural-language search.

        Return only applicable records. A more specific matching scope
        dominates a general default of the same key. Incomparable scopes
        are surfaced as conflict instead of silently choosing. Unrelated
        topics are excluded. Limit reports omission rather than hiding it.
        """
        return {**select_records(self._items,topics=topics,at=at,context=context,limit=limit),
                "projection_revision":self._revision,
                "complete":self._revision==len(self._sources)}
