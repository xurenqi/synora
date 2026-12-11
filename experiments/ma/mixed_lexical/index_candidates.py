"""Read-only research adapter for existing Synora lexical MA and OkapiBM25.
No new index, no database access, no production import hook, no M2 scaling.
Caller supplies the already validated owner-scoped snapshot and BM25 instance
from the SAME ordered history view. Raw candidate weights are preserved.
"""
from collections import defaultdict
from dataclasses import asdict, replace
from datetime import timedelta
from math import log, sqrt
import json
import re
from seed_candidates import propose, PhraseCache

class IndexEvidence:
    def __init__(self, snapshot, bm25):
        from rebuild.ma_runtime.lexical_adapter import VERSION
        if snapshot.get("version")!=1 or snapshot.get("tokenizer")!=VERSION:
            raise ValueError("matching lexical snapshot required")
        self.rows=snapshot["rows"]
        if len(self.rows)!=bm25.n or [r["id"] for r in self.rows]!=bm25.doc_ids:
            raise ValueError("MA/BM25 history mismatch")
        self.n=len(self.rows)
        self.ma_df=dict(snapshot["index"]["df"])
        self.bm25=bm25
        self.memo={}
    def term(self,value):
        if value in self.memo:return self.memo[value]
        # Existing MA idf log((n+1)/(df+.5)) equals existing Okapi formula.
        # MA covers whole lexical terms; BM25 covers its own smaller units.
        # Missing terms are unknown, not zero-frequency evidence.
        if value in self.ma_df: df,source=self.ma_df[value],"ma"
        elif value in self.bm25.df: df,source=self.bm25.df[value],"bm25"
        else: df,source=None,None
        if df is not None and not 0<df<=self.n: raise ValueError("invalid DF")
        idf=log((self.n+1)/(df+.5)) if df is not None else None
        # Bounded monotone mapping with a nonzero floor; not an activation scale.
        specificity=.55 if idf is None else .35+.65*sqrt(idf/log(2*(self.n+1)))
        result=dict(df=df,idf=idf,df_source=source,specificity=specificity)
        self.memo[value]=result
        return result
    def specificity(self,value,kind,temporal):
        return self.term(value)["specificity"]

def ma_provider(model,text):
    """Use real MA primary cut. Preserve repeated offsets and long text.
    Chunk only at the existing run boundaries, and bound every cut to 2048.
    For long unbroken runs, retain the existing 128-character segmentation
    boundary wherever possible (no claim of long-range word recognition).
    """
    from rebuild.ma_runtime.lexical_adapter import STOP, MAX_TEXT
    from rebuild.ma_runtime.lexical_adaptive import RUN
    def valid(w):return w.isalnum() and w not in STOP and (len(w)>1 or model.meaningful(w))
    chunks=[]; start=0
    for m in RUN.finditer(text):
        if m.end()-start>MAX_TEXT and m.start()>start:
            chunks.append((start,m.start()));start=m.start()
        while m.end()-start>MAX_TEXT:
            chunks.append((start,start+MAX_TEXT));start+=MAX_TEXT
    if start<len(text):chunks.append((start,len(text)))
    for a,b in chunks:
        # Skip very long runs of punctuation with no tokens without changing offsets.
        for off in range(a,b,MAX_TEXT):
            part=text[off:min(off+MAX_TEXT,b)]; cursor=0
            for w in model.cut(part):
                pos=part.find(w,cursor)
                if pos<0:raise ValueError("MA cut span mismatch")
                cursor=pos+len(w)
                if valid(w.lower()):yield off+pos,off+cursor,w.lower()

REL_DAY={"大前天":-3,"前天":-2,"昨天":-1,"今天":0,"明天":1,"后天":2,"大后天":3,
         "yesterday":-1,"today":0,"tomorrow":1}

def normalize_dates(rows,reference):
    """Normalize only unambiguous calendar days; preserve parser detail/ranges.
    The small fallback uses stdlib timedelta for literal day deictics only.
    JioNLP remains the independent provider for complex Chinese expressions.
    """
    out=list(rows)
    for x in rows:
        if "jionlp" in x.sources:
            try:
                detail=json.loads(x.value); times=detail["time"]
                if detail["type"]=="time_point" and isinstance(times,list) and len(times)==2 and all(isinstance(v,str) for v in times) and times[0][:10]==times[1][:10] and times[0][11:]=="00:00:00" and times[1][11:]=="23:59:59":
                    out.append(replace(x,value=times[0][:10],kind="date"))
            except (ValueError,KeyError,TypeError):pass
        if x.kind=="relative-cue" and x.value in REL_DAY:
            out.append(replace(x,value=(reference.date()+timedelta(days=REL_DAY[x.value])).isoformat(),kind="date",sources=("calendar-day",)))
    return out

def group_candidates(rows, aliases=(), limit=32):
    """One output per normalized value/type, retaining ALL original spans.
    Families describe overlapping alternatives, repetitions, or explicit aliases.
    They DO NOT adjust weights, decide final recall, or assume semantic neighbors
    are synonyms. Alias evidence must come from a caller-validated vocabulary.
    """
    if not 1<=limit<=128:raise ValueError("limit")
    by_key=defaultdict(list)
    for r in rows:by_key[(r.value,r.kind)].append(r)
    keys=list(by_key); parent=list(range(len(keys))); idx={k:i for i,k in enumerate(keys)}
    def root(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
        return i
    def join(i,j):parent[root(j)]=root(i)
    spans=sorted((r.start,r.end,i) for i,k in enumerate(keys) for r in by_key[k])
    active=[]
    for a,b,i in spans:
        active=[(end,j) for end,j in active if end>a]
        for end,j in active:join(i,j)
        active.append((b,i))
    for a,b in aliases:
        left=[i for i,k in enumerate(keys) if k[0]==a]
        right=[i for i,k in enumerate(keys) if k[0]==b]
        for i in left:
            for j in right:join(i,j)
    output=[]
    for i,k in enumerate(keys):
        xs=by_key[k]; best=max(xs,key=lambda r:r.weight)
        item=asdict(best);item["family"]=root(i)
        item["occurrences"]=sorted({(r.start,r.end,r.raw) for r in xs})
        item["sources"]=sorted({s for r in xs for s in r.sources})
        output.append(item)
    # Reserve one slot for each family before correlated alternatives.
    output.sort(key=lambda r:(-r["weight"],r["start"],r["kind"],r["value"]))
    first=[];rest=[];seen=set()
    for x in output:
        (rest if x["family"] in seen else first).append(x);seen.add(x["family"])
    return sorted((first+rest)[:limit],key=lambda r:(-r["weight"],r["start"]))

def from_index(text,reference,evidence,cache,*,aliases=(),limit=32,model=None):
    from rebuild.ma_runtime.lexical_adapter import model as build_model
    # Caller may reuse its already initialized model for this exact snapshot.
    m=model if model is not None else build_model(evidence.rows)
    raw,errors=propose(text,reference,[r["text"] for r in evidence.rows],cache,
        lambda t:ma_provider(m,t),evidence.bm25,raw_candidates=True,
        specificity_provider=evidence.specificity)
    rows=normalize_dates(raw,reference)
    result=group_candidates(rows,aliases,limit)
    for x in result:
        # Existing IDF is descriptive metadata, not multiplied in this interface.
        # Calendar-derived rows retain the original recognition weight.
        info=evidence.term(x["value"])
        x.update(df=info["df"],idf=info["idf"],df_source=info["df_source"])
    return result,errors
