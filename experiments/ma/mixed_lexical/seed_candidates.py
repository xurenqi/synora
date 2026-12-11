"""Research-only seed proposals. No recall ranking or M2 invocation.
Confidence and context multipliers are uncalibrated experiment heuristics.
BM25 is injected, never rebuilt here. One PhraseCache per owner.
"""
from dataclasses import dataclass, asdict
from datetime import datetime, time
from decimal import Decimal, InvalidOperation
import hashlib
import ipaddress
import json
import math
import re
from english_candidates import english_tokens, runs

@dataclass(frozen=True)
class Seed:
    start: int
    end: int
    raw: str
    value: str
    kind: str
    sources: tuple
    confidence: float
    specificity: float
    weight: float
    family: int
    weight_key: str | None = None

class PhraseCache:
    def __init__(self):
        self.key = None
        self.models = None
        self.builds = 0
        self.window = ()
    def invalidate(self):
        self.key, self.models, self.window = None, None, ()
    def get(self, history, *, append_only=False):
        from gensim.models.phrases import Phrases
        window = tuple(dict.fromkeys(s[:2048] for s in history[-64:]))
        key = hashlib.sha256(json.dumps(window,ensure_ascii=False).encode()).digest()
        if key != self.key:
            # Batch append-only changes; a changed/removed prefix rebuilds immediately.
            if self.key is not None and self.models:
                if window[:len(self.window)] == self.window and len(window)-len(self.window)<8:
                    return self.models
                # Sliding history may reuse a model for <=7 appended events only
                # when caller certifies no edits/deletions. Otherwise rebuild.
                if append_only and len(window)==len(self.window)==64:
                    for shift in range(1,8):
                        if self.window[shift:]==window[:-shift]: return self.models
            docs = [[w for _,_,w in r] for s in window for r in runs(s)]
            models = None
            if docs:
                p1 = Phrases(docs,min_count=2,threshold=.15,scoring='npmi',delimiter='\x1f').freeze()
                p2 = Phrases([p1[d] for d in docs],min_count=2,threshold=.15,scoring='npmi',delimiter='\x1e').freeze()
                models = (p1,p2)
            self.models, self.key, self.window = models, key, window
            self.builds += 1
        return self.models
    def propose(self, text, history, *, append_only=False):
        models = self.get(history,append_only=append_only)
        if not models: return
        p1,p2 = models
        for r in runs(text):
            ws = [w for _,_,w in r]
            for output in (p1[ws],p2[p1[ws]]):
                i = 0
                for w in output:
                    parts = re.split(r'[\x1e\x1f]',w); j = i+len(parts)
                    if ws[i:j] != parts: break
                    if j-i>1: yield r[i][0],r[j-1][1],' '.join(parts)
                    i=j

DOTTED = re.compile(r'(?<![A-Za-z0-9_.])v?\d+(?:\.\d+)+(?:[-+][A-Za-z0-9.]+)?(?![0-9.])',re.I)
ABS = re.compile(r'(?<!\d)\d{4}(?:年\d{1,2}月\d{1,2}[日号]|[-/]\d{1,2}[-/]\d{1,2})(?!\d)|(?<!\d)\d{1,2}:\d{2}(?!\d)')
REL = re.compile(r'大后天|大前天|昨天|今天|明天|后天|前天|上周|下周|tomorrow|yesterday|today',re.I)
TECH = re.compile(r'(?<![A-Za-z0-9_])[A-Za-z][A-Za-z0-9_]*(?:\+{1,2}|#)(?![A-Za-z0-9_+#])')

def propose(text, reference, history, cache, lexical, bm25, limit=32, *, append_only=False, raw_candidates=False, specificity_provider=None):
    """lexical(text) yields (start,end,value) using the existing MA adapter.
    bm25 is the existing owner-scoped index with n and df. Missing df is neutral.
    reference is the original timezone-aware message time, never wall clock.
    """
    if not isinstance(reference,datetime) or reference.utcoffset() is None:
        raise ValueError('timezone-aware historical reference required')
    if len(text)>16384 or not 1<=limit<=128: raise ValueError('research input budget')
    if not isinstance(history,(list,tuple)): raise TypeError('bounded history sequence required')
    candidates,errors={},{}
    temporal=bool(re.search(r'哪天|何时|什么时候|几点|日期|时间|预约|会议|when|date|schedule',text,re.I))
    def emit(a,b,value,kind,source,confidence):
        if not 0<=a<b<=len(text) or not value: return
        key=(a,b,str(value),kind)
        old=candidates.get(key,(0.,set()))
        candidates[key]=(max(old[0],confidence),old[1]|{source})
    def provider(name,fn):
        try: fn()
        except Exception as e: errors[name]=type(e).__name__
    def zh():
        for a,b,v in lexical(text): emit(a,b,v,'lexical','ma',.65)
    provider('ma',zh)
    def en():
        for a,b,v in english_tokens(text): emit(a,b,v,'lexical','nltk',.65)
    provider('nltk',en)
    def phrases():
        for a,b,v in cache.propose(text,history,append_only=append_only): emit(a,b,v,'phrase','gensim',.78)
    provider('gensim',phrases)
    def dates():
        from dateutil.parser import isoparse
        for m in ABS.finditer(text):
            raw=m.group(); normalized=raw.replace('年','-').replace('月','-').rstrip('日号')
            is_time=':' in raw
            try:
                if is_time:
                    h,minute=map(int,raw.split(':')); value=time(h,minute).isoformat()
                else:
                    y,mo,day=map(int,re.split('[-/]',normalized))
                    value=isoparse(f'{y:04d}-{mo:02d}-{day:02d}').date().isoformat()
            except (ValueError,OverflowError): continue
            emit(*m.span(),value,'time' if is_time else 'date','dateutil',.9)
    provider('dateutil',dates)
    def jio():
        import jionlp as jio
        # Extractor provides original offsets, parser uses explicit time base.
        for x in jio.ner.extract_time(text,time_base=[reference.year,reference.month,reference.day,reference.hour,reference.minute,reference.second],with_parsing=True):
            a,b=x['offset']; detail=x.get('detail')
            if detail and text[a:b]==x['text']:
                emit(a,b,json.dumps(detail,ensure_ascii=False,sort_keys=True),'date','jionlp',.8)
    provider('jionlp',jio)
    for m in REL.finditer(text):
        # Preserve relative cue if parser absent; never invent a calendar value.
        if m.group().isascii() and ((m.start()>0 and text[m.start()-1].isascii() and text[m.start()-1].isalnum()) or (m.end()<len(text) and text[m.end()].isascii() and text[m.end()].isalnum())): continue
        emit(*m.span(),m.group().casefold(),'relative-cue','surface',.85 if temporal else .6)
    from packaging.version import Version,InvalidVersion
    for m in DOTTED.finditer(text):
        a,b=m.span(); raw=m.group(); context=text[max(0,a-24):a].casefold(); tail=text[b:b+8]
        unit=bool(re.match(r'(?:v|a|ma|kv|mm|cm|kg|hz)(?![A-Za-z0-9_])|%|伏|米|度',tail,re.I))
        version=bool(re.search(r'python\s*$|版本\s*$|version\s*$|release\s*$|v\s*$',context)) or raw.lower().startswith('v')
        try: emit(a,b,str(Version(raw)),'version','packaging',.94 if version else (.2 if unit else .48))
        except InvalidVersion: pass
        try: emit(a,b,str(ipaddress.ip_address(raw)),'ip','stdlib',.95)
        except ValueError: pass
        try: emit(a,b,str(Decimal(raw)),'number','stdlib',.92 if unit else .55)
        except InvalidOperation: pass
    for m in TECH.finditer(text): emit(*m.span(),m.group().casefold(),'identifier','surface',.9)
    # Same-span/same-value lexical duplicates merge sources, not additive scores.
    # Overlapping spans share one budget; repeated normalized values also share it.
    rows=[]
    for (a,b,v,k),(c,src) in sorted(candidates.items()):
        if specificity_provider is not None:
            spec=specificity_provider(v,k,temporal)
        else:
            n=bm25.n
            df=bm25.df.get(v)
            if n and df is not None and 0<=df<=n:
                idf=math.log1p((n-df+.5)/(df+.5)) # existing Okapi formula
                spec=.2+.8*min(1.,idf/math.log1p((n+.5)/.5))
            else: spec=.5 # missing from old tokenizer is not proof of rarity
        if temporal and k in ('date','time','relative-cue'): spec=max(spec,.85)
        rows.append((a,b,v,k,c,tuple(sorted(src)),spec,c*spec))
    if raw_candidates:
        return [Seed(a,b,text[a:b],v,k,src,c,s,w,-1) for a,b,v,k,c,src,s,w in rows],errors
    # Select after inspecting the entire text, not the first 32 tokens.
    ranked=sorted(rows,key=lambda r:(-r[7],r[0],-(r[1]-r[0]),r[2],r[3]))
    selected=[]; seen=set()
    for r in ranked:
        key=(r[2],r[3]);
        if key in seen: continue
        seen.add(key); selected.append(r)
        if len(selected)==limit: break
    # Union overlapping alternatives into correlated source families.
    groups=[]
    for r in sorted(selected):
        if not groups or r[0]>=max(x[1] for x in groups[-1]): groups.append([r])
        else: groups[-1].append(r)
    result=[]
    for family,group in enumerate(groups):
        total=sum(r[7] for r in group); cap=max(r[7] for r in group)
        for a,b,v,k,c,src,s,w in group:
            result.append(Seed(a,b,text[a:b],v,k,src,c,s,w*cap/total,family))
    return sorted(result,key=lambda x:(-x.weight,x.start,x.kind)),errors
