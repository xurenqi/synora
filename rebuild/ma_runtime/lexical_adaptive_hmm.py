"""HMM-assisted probability segmentation; research only.

Use the immutable frequency prior plus confirmed local evidence. Fall back
to Jieba HMM on ambiguous runs; its unknown words are tentative, not facts.
Confirm only exact HMM boundaries in distinct earlier observations and
diverse left/right neighbors. Do not learn from retrieval queries.
"""
from .lexical_adaptive import Adaptive, HAN, MAX_NEW
import jieba

class AdaptiveHMM(Adaptive):
    def evidence(self,w):
        docs=0;left=set();right=set()
        for text in set(self.history):
            if w not in text: continue
            found=False
            for match in HAN.finditer(text):
                s=match.group()
                if w not in s: continue
                pos=0
                for token in jieba.lcut(s,HMM=True):
                    if token==w:
                        found=True
                        left.add(s[pos-1] if pos else "^")
                        end=pos+len(token)
                        right.add(s[end] if end<len(s) else "$")
                    pos+=len(token)
            docs+=int(found)
        return docs,len(left),len(right)

    def infer(self,s,*,context=True):
        best=self.paths(s,self.personal if context else {})
        words=best[0][1]
        gap=best[0][0]-best[1][0] if len(best)>1 else float("inf")
        singles=[i for i,w in enumerate(words) if len(w)==1]
        low=(any(b==a+1 for a,b in zip(singles,singles[1:]))
             or any(not self.prior.count(w) for w in words if len(w)==1)
             or gap<1.0)
        if not context or not low:
            return words,{},False
        # HMM can propose a word at its first appearance. A tentative
        # pseudo-count is local to this call and never persists by itself.
        proposals={}
        confirmed={}
        for w in jieba.lcut(s,HMM=True):
            if not 2<=len(w)<=MAX_NEW or not HAN.fullmatch(w):continue
            if self.prior.count(w) or w in self.personal:continue
            docs,l,r=self.evidence(w)
            if docs>=2 and l>=2 and r>=2:
                confirmed[w]=min(200,8*docs)
            else:
                proposals[w]=2
        refined=self.paths(s,{**self.personal,**proposals,**confirmed})[0][1]
        return refined,{w:confirmed[w] for w in refined if w in confirmed},True
