"""Research-only source-bound concept annotations for an existing MA snapshot.

No new memory database or retrieval engine. The snapshot's source rows remain
authoritative. Labels are typed nodes, not replacement tokens or assertions of
fact. Every observation is tied to one original message revision.
"""
from collections import defaultdict
from datetime import datetime
from math import isfinite
import hashlib
import json
import re

KINDS={"phrase","identifier","date","datetime","date-range","version","ip","name"}
STRUCT={"identifier","date","datetime","date-range","version","ip"}
PREFIX="@label:"
HALF_LIFE=30.0  # existing MA association decay
MAX_LABELS=16  # per source, including tentative alternatives; experimental

def node_id(kind,value):
    return PREFIX+json.dumps([kind,value],ensure_ascii=False,separators=(",",":"))

def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def _source_time(reference):
    if not isinstance(reference,datetime) or reference.utcoffset() is None:
        raise ValueError("original timezone-aware message time required")
    return reference.isoformat()

def _named(rows,text,model,known_nodes=()):
    # Reuse the existing lexical recognizer and its raw history evidence.
    # Explicit naming context is only a proposal, never an inferred fact.
    for x in rows:
        if x.kind!="lexical" or len(x.value)<2:continue
        before=text[max(0,x.start-12):x.start]
        explicit=bool(re.search(r'(?:代号|项目名|名称|命名为|叫做|叫)\s*[:：]?\s*$',before))
        unknown=all("\u3400"<=c<="\u9fff" for c in x.value) and not model.prior.count(x.value)
        historical=False
        if unknown:
            docs,left,right=model.raw_evidence(x.value)
            historical=docs>=2 and len(left)>=2 and len(right)>=2
        indexed=node_id('name',x.value) in known_nodes
        if explicit or historical or indexed:
            from dataclasses import replace
            confidence=.8 if explicit else .72 if historical else x.confidence
            source='explicit-name' if explicit else 'ma-history-name' if historical else 'indexed-name'
            yield replace(x,kind='name',confidence=confidence,weight=x.specificity*confidence,
                          sources=tuple(sorted(set(x.sources)|{source})))

def recognize(text,reference,evidence,cache,model,*,known_nodes=()):
    """Reuse the already tested mixed providers; no new DF, no weight rescaling."""
    from seed_candidates import propose
    from index_candidates import ma_provider,normalize_dates,group_candidates
    _source_time(reference)
    raw,errors=propose(text,reference,[r["text"] for r in evidence.rows],cache,
        lambda t:ma_provider(model,t),evidence.bm25,raw_candidates=True,
        specificity_provider=evidence.specificity)
    rows=normalize_dates(raw,reference,text)
    rows.extend(_named(rows,text,model,known_nodes))
    # Group once over the full proposal set, before limiting labels.  Ordinary
    # words keep their previous ID and all source spans. No new IDF here.
    # Reuse same grouping for query; for write metadata use source-local family.
    grouped=group_candidates(rows,limit=128)
    lexical=[r for r in grouped if r["kind"] in {"lexical","relative-cue","number"}]
    result=[]
    for x in grouped:
        if x["kind"] not in KINDS:continue
        # Structural ambiguity remains recorded as a tentative hypothesis.
        # Competing number/IP candidates only challenge overlapping versions.
        competitors=[r for r in grouped if r["kind"] in {"number","version","ip"}
          and r["kind"]!=x["kind"] and r["start"]<x["end"] and x["start"]<r["end"]]
        ambiguous=x["kind"] in {"version","ip"} and (x["confidence"]<.8 or any(
            r["confidence"]>=x["confidence"]-.12 for r in competitors))
        # Keep per-occurrence split members (not a global synonym edge).
        members=[]
        for a,b,_ in x["occurrences"]:
            for r in lexical:
                for c,d,_ in r["occurrences"]:
                    if a<d and c<b:
                        members.append(dict(value=r["value"],start=c,end=d))
        result.append(dict(node=node_id(x["kind"],x["value"]),kind=x["kind"],value=x["value"],
            confidence=x["confidence"],specificity=x["specificity"],weight=x["weight"],
            occurrences=x["occurrences"],sources=x["sources"],family=x["family"],
            members=sorted({(r["value"],r["start"],r["end"]) for r in members}),
            ambiguous=ambiguous,evidence=x["evidence"]))
    result.sort(key=lambda x:(x["ambiguous"],-x["confidence"],-len(x["value"]),x["node"]))
    return result[:MAX_LABELS-1],errors

def observe(snapshot,row,reference,evidence,cache,model,previous=None):
    """Return derived annotations attached to the existing snapshot, not a new DB.

    Caller provides the original source row and the BEFORE-write lexical view.
    Corrections/deletions are explicit source lifecycle events, not guesses from
    chat text. Replace a revised row's observations instead of reinforcing it.
    """
    ts=_source_time(reference)
    if row["id"] in {r["id"] for r in evidence.rows}:
        raise ValueError("recognition must use pre-write history")
    current={r["id"]:r for r in snapshot["rows"]}
    if row["id"] not in current or current[row["id"]]["text"]!=row["text"]:
        raise ValueError("source row must exist in the destination snapshot")
    if not isfinite(row["day"]) or abs(row["day"]-reference.timestamp()/86400)>1e-8:
        raise ValueError("original timestamp and source day disagree")
    tags,errors=recognize(row["text"],reference,evidence,cache,model)
    # Occurrence date is a different namespace and is not a textual span.
    date=reference.date().isoformat()
    tags.append(dict(node=node_id("message-date",date),kind="message-date",value=date,
        confidence=1.,specificity=None,weight=None,occurrences=[],sources=["message-metadata"],
        family=-1,members=[],ambiguous=False,evidence=[]))
    prior={} if previous is None else previous
    sources={ref:obs for ref,obs in prior.items() if ref in current and
        obs["source_digest"]==_digest(current[ref]["text"]) and obs["day"]==current[ref]["day"]}
    sources[row["id"]]=dict(source_digest=_digest(row["text"]),day=row["day"],reference=ts,tags=tags)
    return sources,errors

def reconcile(snapshot,sources):
    """Discard annotations whose authoritative source is deleted/revised.
    A corrected timestamp requires explicit replacement at observe().
    """
    live={r["id"]:r for r in snapshot["rows"]}
    return {ref:obs for ref,obs in sources.items() if ref in live and
            obs["source_digest"]==_digest(live[ref]["text"]) and obs["day"]==live[ref]["day"]}

def active_view(snapshot,sources,day):
    """Finite owner-window, source-backed labels. No query-side reinforcement.

    Strong structure becomes observed immediately; names/phrases require two
    distinct raw documents for reinforcement unless independently recognized
    by the historical provider. Decay reuses the existing 30-day time scale.
    Thresholds are research heuristics, not permanent storage rules.
    """
    sources=reconcile(snapshot,sources)
    by_node=defaultdict(list)
    for ref,obs in sources.items():
        if obs["day"]>day:continue
        for tag in obs["tags"]:
            by_node[tag["node"]].append((ref,obs,tag))
    active={}; states={}
    for node,items in by_node.items():
        usable=[(ref,obs,t) for ref,obs,t in items if not t["ambiguous"]]
        docs={obs["source_digest"] for ref,obs,t in usable}
        last=max((obs["day"] for ref,obs,t in usable),default=day)
        strength=max((t["confidence"]*2**(-(day-obs["day"])/HALF_LIFE)
            for ref,obs,t in usable),default=0.)
        k=items[0][2]["kind"]
        if not usable:status="tentative"
        elif strength<.15:status="dormant"
        elif len(docs)>=2:status="reinforced"
        elif k in STRUCT or k=="message-date" or k=="phrase" and any("gensim" in t["sources"] for _,_,t in usable) or any("ma-history-name" in t["sources"] for _,_,t in usable):status="observed"
        else:status="tentative"
        states[node]=dict(status=status,strength=strength,distinct_sources=len(docs),last_day=last)
        if status in {"observed","reinforced"}:
            for ref,obs,t in usable:
                # A recently mentioned label does not revive an obsolete source edge.
                if t["confidence"]*2**(-(day-obs["day"])/HALF_LIFE)>=.15:
                    active.setdefault(ref,[]).append(t)
    return active,states

def query_nodes(text,reference,evidence,cache,model,*,date_role="mentioned",known_nodes=()):
    tags,errors=recognize(text,reference,evidence,cache,model,known_nodes=known_nodes)
    if date_role not in {"mentioned","message-date"}:raise ValueError("explicit date role required")
    nodes=[]
    for t in tags:
        if t["ambiguous"]:continue
        if date_role=="message-date" and t["kind"]=="date":
            t={**t,"node":node_id("message-date",t["value"]),"kind":"message-date"}
        nodes.append(t)
    return nodes,errors
