"""Shared raw-document evidence for compound/constituent competition.

A relation records A, B, AB from the SAME document set. The parent uses
both conditional adjacency probabilities. Children inherit only a bounded
boundary credit or penalty from the parent, not additional occurrences.
No generated token, query or prior iteration is an observation.
"""
from collections import defaultdict
from math import log,log1p
from adaptive import HAN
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
        # Child occurrence inside a parent is evidence of a substring,
        # not automatically a standalone lexical token. Reuse existing
        # source positions rather than adding parent counts to child counts.
        # Take the most informative supported relation, never sum overlapping
        # evidence from multiple ancestors.
        credits=[]
        for r in relations:
            if r["parent_docs"]<2:continue
            for side in ("a","b"):
                if r[side]!=w:continue
                total=r[side+"_docs"]
                outside=r[side+"_outside"]
                if total<2:continue
                # Independent usage favors the child, exclusive containment
                # favors the parent. Smoothing keeps rare evidence reversible.
                c=log((outside+.5)/(max(0,total-outside)+.5))
                credits.append(max(-2.,min(2.,.5*c)))
        return max(credits,key=lambda x:abs(x)) if credits else 0.
