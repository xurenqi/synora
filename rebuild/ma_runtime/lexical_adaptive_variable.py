"""Variable-length lexical candidates and a separate MA feature adapter.

Resource bounds are per run and candidate budget, not a target word length.
Repeated-span proposals are provisional; only independent HMM evidence can
confirm them. This is a research model, not calibrated probabilities.
"""
from .lexical_adaptive import Prior, HAN, RUN, MAX_TEXT
from .lexical_adaptive_hmm import AdaptiveHMM
from .lexical_adaptive import Adaptive
from difflib import SequenceMatcher
from math import log
import jieba
import jieba.posseg as pseg

class VariablePrior(Prior):
    def __init__(self,domain_dir=None):
        super().__init__(domain_dir)
        # Restore longer dictionary words excluded by the previous prototype.
        self.freq.update({w:n for w,n in jieba.dt.FREQ.items()
                          if n>0 and len(w)<=128 and HAN.fullmatch(w)})
        self.total=sum(self.freq.values())+sum(self.domain.values())+1
        self.maxword=max(map(len,(*self.freq,*self.domain)))
        pseg.dt.initialize()

class Variable(AdaptiveHMM):
    def paths(self,s,extra=None):
        extra=extra or {}
        width=min(len(s),max(self.prior.maxword,max(map(len,extra),default=1)))
        den=log(self.prior.total+sum(extra.values()))
        dp=[[] for _ in range(len(s)+1)]
        dp[-1]=[(0.,())]
        for i in range(len(s)-1,-1,-1):
            options=[]
            for j in range(i+1,min(len(s),i+width)+1):
                w=s[i:j];n=self.prior.count(w)+extra.get(w,0)
                if not n and j!=i+1:continue
                score=log(max(1,n))-den
                for tail,path in dp[j]:
                    options.append((score+tail,(w,)+path))
            dp[i]=sorted(options,key=lambda x:(-x[0],x[1]))[:4]
        return dp[0]

    def analyze(self,s,context=True):
        paths=self.paths(s,self.personal if context else {})
        words=paths[0][1]
        gap=paths[0][0]-paths[1][0] if len(paths)>1 else float("inf")
        singles=[i for i,w in enumerate(words) if len(w)==1]
        low=(any(b==a+1 for a,b in zip(singles,singles[1:]))
             or any(not self.prior.count(w) for w in words if len(w)==1)
             or gap<1.)
        if not context or not low:return paths,{},False
        # HMM candidates can have any length within the computational run.
        hmm={w for w in jieba.lcut(s,HMM=True) if len(w)>1 and
             HAN.fullmatch(w) and not self.prior.count(w) and w not in self.personal}
        repeated=set()
        # Maximal exact shared spans, not sliding fixed-length bigrams.
        for text in sorted(set(self.history)):
            for old in HAN.findall(text):
                for b in SequenceMatcher(None,s,old,autojunk=False).get_matching_blocks():
                    if b.size>1:
                        w=s[b.a:b.a+b.size]
                        if not self.prior.count(w) and w not in self.personal:repeated.add(w)
        scores=[]
        for w in repeated:
            docs,l,r=Adaptive.evidence(self,w)
            if docs>=2 and l>=2 and r>=2:
                scores.append((docs,min(l,r),w))
        # Cap provisional vocabulary size, not word length.
        ranked=sorted(scores,key=lambda x:(-x[0],-x[1],x[2]))[:16]
        provisional={w:2 for w in hmm}
        provisional.update({w:min(16,2*docs) for docs,_,w in ranked})
        confirmed={}
        for w in provisional:
            docs,l,r=self.evidence(w)
            if docs>=2 and l>=2 and r>=2:confirmed[w]=min(200,8*docs)
        paths=self.paths(s,{**self.personal,**provisional,**confirmed})
        return paths,confirmed,True

    def infer(self,s,*,context=True):
        paths,confirmed,used=self.analyze(s,context)
        words=paths[0][1]
        return words,{w:confirmed[w] for w in words if w in confirmed},used

    @staticmethod
    def meaningful(w):
        if len(w)!=1:return True
        # Use pre-existing POS tags, not all isolated characters. Explicit
        # negation and direction words are useful even with adverb tags.
        if w in {"不","没","无","非","左","右","上","下","开","关"}:return True
        tag=pseg.dt.word_tag_tab.get(w,"")
        return tag in {"n","v","a","vn","an","nr","ns","nt","nz","eng"}

    def features(self,text,stop,*,singles=True,alternatives=True):
        if len(text)>MAX_TEXT:raise ValueError("text limit")
        main=[];extra=[]
        for s in RUN.findall(text):
            if not HAN.fullmatch(s):
                main.append(s);continue
            for i in range(0,len(s),128):
                paths,_,low=self.analyze(s[i:i+128])
                main.extend(paths[0][1])
                if alternatives and low:
                    for score,ws in paths[1:]:
                        if paths[0][0]-score<=2.:
                            extra.extend(w for w in ws if len(w)>1 and w not in paths[0][1])
        def valid(w):
            return w.isalnum() and w not in stop and (len(w)>1 or (singles and self.meaningful(w)))
        # Primary segmentation gets the feature budget first. Alternatives
        # are bounded, do not persist as learned words, and are not bigrams.
        base=sorted({w.lower() for w in main if valid(w.lower())})[:32]
        more=sorted({w.lower() for w in extra if valid(w.lower())}-set(base))[:min(8,32-len(base))]
        return sorted(base+more)
