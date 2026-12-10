"""Bounded adaptive unigram segmentation research prototype, not production code.

Jieba's public frequency dictionary is the prior. Domain DF lists supply only
a bounded pseudo-count for absent terms, never raw counts in the same units.
Personal evidence is derived from previous observed text, not previous
predictions. One instance per owner; no shared mutable dictionary.
"""
from collections import deque
from math import log, log1p
from pathlib import Path
import re

HAN=re.compile(r"[\u3400-\u9fff]+")
RUN=re.compile(r"[\u3400-\u9fff]+|[A-Za-z0-9]+")
MAX_HISTORY=64
MAX_WORD=12
MAX_NEW=6
MAX_TEXT=2048
MAX_PERSONAL=256

class Prior:
    def __init__(self, domain_dir=None):
        import jieba
        jieba.initialize()
        self.freq={w:n for w,n in jieba.dt.FREQ.items() if n>0 and len(w)<=MAX_WORD and HAN.fullmatch(w)}
        self.domain={}
        if domain_dir:
            for name in ("IT","diming","lishimingren"):
                p=Path(domain_dir)/("THUOCL_"+name+".txt")
                entries=[]
                for line in p.read_text(encoding="utf-8-sig").splitlines():
                    parts=line.split()
                    if len(parts)!=2 or not parts[1].isdigit(): continue
                    w,df=parts[0],int(parts[1])
                    if 2<=len(w)<=MAX_WORD and HAN.fullmatch(w) and df>0:
                        entries.append((w,df))
                peak=max((d for w,d in entries),default=1)
                # Per-source normalized log DF, bounded pseudo-count.
                for w,df in entries:
                    if w not in self.freq:
                        self.domain[w]=max(self.domain.get(w,0),2+int(48*log1p(df)/log1p(peak)))
        self.total=sum(self.freq.values())+sum(self.domain.values())+1
        self.logtotal=log(self.total)
    def count(self,w):
        return self.freq.get(w,self.domain.get(w,0))

class AdaptiveV2:
    def __init__(self,prior):
        self.prior=prior
        self.history=deque(maxlen=MAX_HISTORY)
        self.personal={}
        self.fallbacks=0
        self.observations=0

    def paths(self,s,extra=None):
        """Exact best and runner-up paths in a bounded unigram DAG."""
        extra=extra or {}
        # Personal evidence is a small bounded pseudo-count adjustment.
        den=log(self.prior.total+sum(extra.values()))
        dp=[[] for _ in range(len(s)+1)]
        dp[-1]=[(0.,())]
        for i in range(len(s)-1,-1,-1):
            options=[]
            for j in range(i+1,min(len(s),i+MAX_WORD)+1):
                w=s[i:j]
                n=self.prior.count(w)+extra.get(w,0)
                if not n and j!=i+1: continue
                score=log(max(1,n))-den
                for tail,path in dp[j]:
                    options.append((score+tail,(w,)+path))
            dp[i]=sorted(options,key=lambda x:(-x[0],x[1]))[:2]
        return dp[0]

    def evidence(self,w):
        left=set();right=set();docs=0
        for text in set(self.history):
            found=False
            for m in HAN.finditer(text):
                s=m.group()
                start=0
                while (i:=s.find(w,start))>=0:
                    found=True
                    left.add(s[i-1] if i else "^")
                    j=i+len(w)
                    right.add(s[j] if j<len(s) else "$")
                    start=i+1
            docs+=int(found)
        return docs,len(left),len(right)

    def infer(self,s,*,context=True):
        best=self.paths(s,self.personal if context else {})
        words=best[0][1]
        gap=best[0][0]-best[1][0] if len(best)>1 else float("inf")
        # A heuristic ambiguity flag, not a calibrated posterior.
        singles=[];pos=0
        for w in words:
            if len(w)==1: singles.append(pos)
            pos+=len(w)
        adjacent=any(b==a+1 for a,b in zip(singles,singles[1:]))
        unknown=any(len(w)==1 and not self.prior.count(w) for w in words)
        low=adjacent or unknown or gap<1.0
        if not context or not low or not self.history:
            return words,{},False
        # Seek a repeated unknown span crossing an existing boundary near
        # singleton fragments. Never learn from the query itself.
        boundaries=set();pos=0
        for w in words[:-1]:
            pos+=len(w);boundaries.add(pos)
        # Use the immutable prior to identify contiguous singleton runs,
        # so an early personal prefix cannot hide unresolved characters.
        base_words=self.paths(s)[0][1]
        runs=[];start=None;offset=0
        for token in (*base_words,""):
            if len(token)==1:
                if start is None:start=offset
            else:
                if start is not None and offset-start>=2:
                    runs.append((start,offset))
                start=None
            offset+=len(token)
        candidates={}
        for i in range(len(s)):
            for j in range(i+2,min(len(s),i+MAX_NEW)+1):
                w=s[i:j]
                if self.prior.count(w) or w in self.personal: continue
                if not any(i<b<j for b in boundaries): continue
                if not any(i<=p<j for p in singles): continue
                if any(i<b and j>a and not (i<=a and j>=b) for a,b in runs): continue
                docs,l,r=self.evidence(w)
                if docs>=2 and l>=2 and r>=2:
                    # Saturated document-count prior, not a fitted probability.
                    candidates[w]=min(200,8*docs)
        if not candidates:
            return words,{},True
        extra={**self.personal,**candidates}
        refined=self.paths(s,extra)[0][1]
        # Only selected candidates are eligible for learning. Repetition
        # and diverse boundaries are required before this selection.
        return refined,{w:candidates[w] for w in refined if w in candidates},True

    def cut(self,text,*,context=True,learn=False):
        if len(text)>MAX_TEXT: raise ValueError("text limit")
        out=[];new={};fallback=False
        for m in RUN.finditer(text):
            s=m.group()
            if HAN.fullmatch(s):
                # Bound inference work for long runs; no cross-chunk learning.
                for i in range(0,len(s),128):
                    ws,learned,used=self.infer(s[i:i+128],context=context)
                    out.extend(ws);new.update(learned);fallback|=used
            else:
                out.append(s)
        if learn:
            self.observations+=1
            self.fallbacks+=int(fallback)
            self.history.append(text)
            self.personal.update(new)
            # Rebuild learned evidence against the bounded live history;
            # no indefinite reinforcement or stale ungrounded tokens.
            self.personal={w:min(200,8*docs) for w in self.personal
                           for docs,l,r in [self.evidence(w)] if docs>=2 and l>=2 and r>=2}
            self.personal=dict(sorted(self.personal.items(),key=lambda kv:(-kv[1],kv[0]))[:MAX_PERSONAL])
        return out
