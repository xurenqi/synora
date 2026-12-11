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

def _independent_text(text):
    # Raw digest remains authoritative for invalidation; this key only deduplicates
    # whitespace/case variants for reinforcement, not source identity.
    normalized=" ".join(text.casefold().split())
    normalized=re.sub(r"(?<=[\u3400-\u9fff])\s+|\s+(?=[\u3400-\u9fff])","",normalized)
    return _digest(normalized)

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
        if explicit and x.value.isascii() and re.match(r'[^\S\r\n]+[A-Za-z][A-Za-z0-9]*',text[x.end:]):
            explicit=False  # do not promote the first word of a full designation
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

def _known_and_explicit_english(text,known_nodes,evidence):
    """Reuse existing English run boundaries and typed nodes already observed.
    An explicit bounded Title Case designation is a tentative name, even before
    the phrase learner has enough examples. Never create labels from arbitrary
    capitalization alone. Existing nodes are looked up, not newly indexed.
    """
    from english_candidates import runs
    from seed_candidates import Seed
    known=set(known_nodes)
    widths=set()
    for node in known:
        try:k,v=json.loads(node[len(PREFIX):])
        except (ValueError,TypeError):continue
        if k in {"name","phrase"} and " " in v and v.isascii():widths.add(len(v.split()))
    for run in runs(text):
        a=run[0][0]
        prefix=text[max(0,a-16):a]
        explicit=bool(re.search(r'(?:代号|项目名(?:称)?|名称|命名为|叫做|叫)\s*[:：]?\s*$',prefix))
        # Require two or more title/uppercase words, no punctuation or newline.
        n=0
        if explicit:
            for start,end,_ in run:
                raw=text[start:end]
                if not raw[:1].isupper():break
                n+=1
            if 2<=n<=8:
                b=run[n-1][1];v=" ".join(w for _,_,w in run[:n])
                spec=evidence.specificity(v,"name",False)
                yield Seed(a,b,text[a:b],v,"name",("explicit-name",),.8,spec,.8*spec,-1)
        for n in widths:
            if n>len(run):continue
            for i in range(len(run)-n+1):
                v=" ".join(w for _,_,w in run[i:i+n])
                a,b=run[i][0],run[i+n-1][1]
                for k in ("name","phrase"):
                    if node_id(k,v) not in known:continue
                    spec=evidence.specificity(v,k,False)
                    yield Seed(a,b,text[a:b],v,k,("indexed-label",),.72,spec,.72*spec,-1)

def recognize(text,reference,evidence,cache,model,*,known_nodes=(),include_grouped=False):
    """Reuse the already tested mixed providers; no new DF, no weight rescaling."""
    from seed_candidates import propose
    from index_candidates import ma_provider,normalize_dates,group_candidates
    _source_time(reference)
    raw,errors=propose(text,reference,[r["text"] for r in evidence.rows],cache,
        lambda t:ma_provider(model,t),evidence.bm25,raw_candidates=True,
        specificity_provider=evidence.specificity)
    rows=normalize_dates(raw,reference,text)
    rows.extend(_named(rows,text,model,known_nodes))
    rows.extend(_known_and_explicit_english(text,known_nodes,evidence))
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
    result=result[:MAX_LABELS-1]
    return (result,errors,grouped) if include_grouped else (result,errors)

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
    if row["id"] not in current or any(current[row["id"]].get(k)!=row.get(k) for k in ("text","day","parent")):
        raise ValueError("source row must exist in the destination snapshot")
    if not isfinite(row["day"]) or abs(row["day"]-reference.timestamp()/86400)>1e-8:
        raise ValueError("original timestamp and source day disagree")
    if any(r["day"]>row["day"] for r in evidence.rows):
        raise ValueError("future evidence in pre-write view")
    prior={} if previous is None else reconcile(snapshot,previous)
    known={t["node"] for ref,obs in prior.items() if ref!=row["id"] and obs["day"]<=row["day"]
           for t in obs["tags"] if t["kind"] in {"name","phrase"} and not t["ambiguous"]
           and t["confidence"]*2**(-(row["day"]-obs["day"])/HALF_LIFE)>=.15}
    tags,errors=recognize(row["text"],reference,evidence,cache,model,known_nodes=known)
    # Occurrence date is a different namespace and is not a textual span.
    date=reference.date().isoformat()
    tags.append(dict(node=node_id("message-date",date),kind="message-date",value=date,
        confidence=1.,specificity=None,weight=None,occurrences=[],sources=["message-metadata"],
        family=-1,members=[],ambiguous=False,evidence=[]))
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
    distinct surviving, recent source observations. Derived recognition alone
    cannot outlive the supporting observations. Decay uses the existing scale.
    Thresholds are research heuristics, not permanent storage rules.
    """
    sources=reconcile(snapshot,sources)
    live={r["id"]:r for r in snapshot["rows"]}
    by_node=defaultdict(list)
    for ref,obs in sources.items():
        if obs["day"]>day:continue
        for tag in obs["tags"]:
            by_node[tag["node"]].append((ref,obs,tag))
    active={}; states={}
    for node,items in by_node.items():
        usable=[(ref,obs,t) for ref,obs,t in items if not t["ambiguous"]]
        recent=[(ref,obs,t) for ref,obs,t in usable if t["confidence"]*2**(-(day-obs["day"])/HALF_LIFE)>=.15]
        docs={_independent_text(live[ref]["text"]) for ref,obs,t in recent}
        last=max((obs["day"] for ref,obs,t in usable),default=day)
        per_doc={}
        for ref,obs,t in recent:
            h=_independent_text(live[ref]["text"])
            per_doc[h]=max(per_doc.get(h,0.),t["confidence"]*2**(-(day-obs["day"])/HALF_LIFE))
        strength=min(1.,sum(per_doc.values()))
        k=items[0][2]["kind"]
        if not usable:status="tentative"
        elif not recent:status="dormant"
        elif len(docs)>=2:status="reinforced"
        elif k in STRUCT or k=="message-date":status="observed"
        else:status="tentative"
        states[node]=dict(status=status,strength=strength,distinct_sources=len(docs),last_day=last)
        if status in {"observed","reinforced"}:
            for ref,obs,t in recent:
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


# Contextual confidence only, not an activation normalization or a second IDF.
# A small nonzero factor preserves exploratory evidence from unmatched structure.
FRAGMENT_FACTOR=.2
def _fragment_context(text,tags,active_nodes,date_role):
    from seed_candidates import ABS
    spans=[]
    for t in tags:
        if t["ambiguous"] or t["kind"] not in {"ip","version","date","datetime","date-range"}:continue
        node=node_id("message-date",t["value"]) if date_role=="message-date" and t["kind"]=="date" else t["node"]
        for a,b,raw in t["occurrences"]:
            # Only explicit numeric structures; relative words stay ordinary.
            if re.search(r'\d',raw) and (t["kind"] in {"ip","version"} or re.search(r'[-/:年月日号]',raw)):
                spans.append((a,b,node in active_nodes))
    # Full explicit malformed dates/times were rejected by the recognizer.
    # Keep their literal fragments but do not treat them as strong exact cues.
    for m in ABS.finditer(text):
        a,b=m.span()
        if not any(c<=a and b<=d for c,d,_ in spans):spans.append((a,b,False))
    return spans

def _contextual_lexical(r,spans):
    # Same term may occur independently elsewhere. Never penalize that occurrence.
    # A mapped full structure is not a reason to suppress its constituent words.
    if not r["occurrences"]:return r
    def unmatched(a,b):
        return any(c<=a and b<=d and not hit for c,d,hit in spans) and not any(
            c<=a and b<=d and hit for c,d,hit in spans)
    if not all(unmatched(a,b) for a,b,_ in r["occurrences"]):return r
    # Keep meaningful standalone and relative Chinese words intact; narrow this
    # adjustment to numeric/date-unit pieces inside the literal span.
    if not re.fullmatch(r'(?i)v?\d[\d./:+-]*[年月日号]?',r["value"]) and r["value"] not in {"年","月","日","号"}:
        return r
    return {**r,"raw_weight":r["weight"],"raw_confidence":r["confidence"],
            "confidence":r["confidence"]*FRAGMENT_FACTOR,
            "weight":r["weight"]*FRAGMENT_FACTOR,"fragment_factor":FRAGMENT_FACTOR}

def query_packet(text,reference,evidence,cache,model,active_nodes,*,date_role="mentioned"):
    """M2 handoff: typed node IDs and contextual candidate confidence.
    No activation normalization, no additional IDF, no inference of synonyms.
    For unmatched structural fragments, optional raw_weight/raw_confidence retain
    the prior score; existing weight remains confidence * specificity.
    Family IDs are local to this ONE query. Include ordinary and tag proposals
    with matching IDs even if a node is not present in the current graph.
    """
    if date_role not in {"mentioned","message-date"}:raise ValueError("explicit date role required")
    active_nodes=set(active_nodes)
    tags,errors,grouped=recognize(text,reference,evidence,cache,model,
        known_nodes=active_nodes,include_grouped=True)
    spans=_fragment_context(text,tags,active_nodes,date_role)
    seeds=[]
    for r in grouped:
        if r["kind"]!="lexical":continue
        seeds.append({**_contextual_lexical(r,spans),"node":r["value"],"mapped":r["value"] in evidence.ma_df})
    for t in tags:
        if t["ambiguous"]:continue
        if date_role=="message-date" and t["kind"]=="date":
            t={**t,"kind":"message-date","node":node_id("message-date",t["value"])}
        seeds.append({**t,"mapped":t["node"] in active_nodes})
    return dict(seeds=seeds,errors=errors,scale="raw",family_scope="query")
