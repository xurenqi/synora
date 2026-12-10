"""Shared raw-document evidence for compound/constituent competition.

A relation records A, B, AB from the SAME document set. The parent uses
both conditional adjacency probabilities. Children inherit only a bounded
boundary credit or penalty from the parent, not additional occurrences.
No generated token, query or prior iteration is an observation.
"""
from collections import defaultdict
from math import log,log1p
from .lexical_adaptive import HAN
from functools import lru_cache

class FamilyEvidence:
    def __init__(self,history):
        self.docs=tuple(tuple(HAN.findall(t)) for t in sorted(set(history)))
        self.n=len(self.docs)
        self._occ={}
        self._relations={}
    def occurrences(self,w):
        if w not in self._occ:
            found=set()
            for d,runs in enumerate(self.docs):
                for r,s in enumerate(runs):
                    p=0
                    while (i:=s.find(w,p))>=0:
                        found.add((d,r,i));p=i+1
            self._occ[w]=frozenset(found)
        return self._occ[w]
    def df(self,w):
        return len({d for d,r,i in self.occurrences(w)})
    def relation(self,a,b):
        key=(a,b)
        if key in self._relations:return self._relations[key]
        p=a+b
        aa,bb,pp=map(self.occurrences,(a,b,p))
        # Exact adjacency at the same occurrence, not just co-membership
        # in the same document. Each distinct source gets one vote per role.
        da={d for d,r,i in aa};db={d for d,r,i in bb};dp={d for d,r,i in pp}
        inside_a=set(pp)
        inside_b={(d,r,i+len(a)) for d,r,i in pp}
        independent_a={d for d,r,i in aa-inside_a}
        independent_b={d for d,r,i in bb-inside_b}
        pa=(len(dp)+.5)/(len(da)+1)
        pb=(len(dp)+.5)/(len(db)+1)
        # Association odds relative to independent document prevalence.
        ratio=log((len(dp)+.5)*(self.n+1)/((len(da)+.5)*(len(db)+.5)))
        # Bounded signed evidence: both adjacency directions are relevant.
        merge=.5*(log(pa/(1-pa))+log(pb/(1-pb)))
        merge=max(-4.,min(4.,merge))
        result=dict(a=a,b=b,parent=p,parent_docs=len(dp),a_docs=len(da),b_docs=len(db),
                    a_outside=len(independent_a),b_outside=len(independent_b),
                    p_b_after_a=pa,p_a_before_b=pb,association=ratio,
                    merge_log_odds=merge)
        self._relations[key]=result
        return result
    def child_credit(self,w,relations):
        # Union parent-covered source positions, never count them twice.
        occ=self.occurrences(w)
        covered=set()
        for r in relations:
            if r["parent_docs"]<2:continue
            pp=self.occurrences(r["parent"])
            if r["a"]==w:covered.update(pp)
            if r["b"]==w:covered.update((d,k,i+len(r["a"])) for d,k,i in pp)
        if not covered:return 0.
        all_docs={d for d,k,i in occ}
        outside={d for d,k,i in occ-covered}
        exclusive=all_docs-outside
        # Each source is counted once, even when parent families overlap.
        return max(-2.,min(2.,.5*log((len(outside)+.5)/(len(exclusive)+.5))))

    def extensions(self,w):
        # Find repeated left/right extensions from aligned child positions.
        # No language-level fixed maximum word length; 128 is the run budget.
        occ=sorted(self.occurrences(w))[:64]
        proposals=set()
        for x,(d,r,i) in enumerate(occ):
            a=self.docs[d][r]
            for e,t,j in occ[x+1:]:
                if d==e:continue
                b=self.docs[e][t]
                k=0
                while k<128-len(w) and i+len(w)+k<len(a) and j+len(w)+k<len(b) and a[i+len(w)+k]==b[j+len(w)+k]:k+=1
                if k:proposals.add((w,a[i+len(w):i+len(w)+k]))
                k=0
                while k<128-len(w) and i-k-1>=0 and j-k-1>=0 and a[i-k-1]==b[j-k-1]:k+=1
                if k:proposals.add((a[i-k:i],w))
        return proposals
