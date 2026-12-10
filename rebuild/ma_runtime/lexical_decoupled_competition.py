"""Evidence-scored segmentation lattice. No MA scoring changes.

A lexical prior is frozen. An unknown span competes against the best
ordinary segmentation of that same span, rather than receiving an arbitrary
global unigram count that favors long words. History contributes only from
previous raw observations. Scores and posterior masses are model-internal,
not calibrated probabilities of correctness.
"""
from .lexical_adaptive import HAN, RUN, MAX_TEXT, MAX_PERSONAL
from .lexical_adaptive_variable import Variable
from collections import Counter
from math import log,log1p,exp,isfinite
from functools import lru_cache
import jieba
import jieba.posseg as pseg
from .lexical_family_evidence import FamilyEvidence

NEG=float("-inf")
def lse(xs):
    xs=list(xs)
    if not xs:return NEG
    m=max(xs)
    return m+log(sum(exp(x-m) for x in xs)) if isfinite(m) else m

class DecoupledCompetition(Variable):
    def raw_evidence(self,w):
        left=Counter();right=Counter();docs=0
        for text in set(self.history):
            found=False
            for old in HAN.findall(text):
                start=0
                while (i:=old.find(w,start))>=0:
                    found=True;end=i+len(w)
                    left[old[i-1] if i else "^"]+=1
                    right[old[end] if end<len(old) else "$"]+=1
                    start=i+1
            docs+=int(found)
        return docs,left,right

    def candidates(self,s):
        # All maximal shared spans at each alignment, not one arbitrarily
        # chosen alignment, and no fixed word size.
        spans=set()
        for text in set(self.history):
            for old in HAN.findall(text):
                for i in range(len(s)-1):
                    p=s[i:i+2];start=0
                    while (j:=old.find(p,start))>=0:
                        start=j+1
                        if i and j and s[i-1]==old[j-1]:continue
                        k=2
                        while i+k<len(s) and j+k<len(old) and s[i+k]==old[j+k]:k+=1
                        spans.add(s[i:i+k])
        return spans

    def _region_lattice(self,s,context=True,hmm_candidates=()):
        base=self.paths(s)
        best=base[0][1]
        gap=base[0][0]-base[1][0] if len(base)>1 else float("inf")
        singles=[i for i,w in enumerate(best) if len(w)==1]
        uncertain=(gap<1.2 or any(b==a+1 for a,b in zip(singles,singles[1:]))
                   or any(self.prior.count(w)<80 for w in best)
                   or any(w in s for w in self.personal))
        hmm=set(jieba.lcut(s,HMM=True))|{w for w in hmm_candidates if w in s}
        proposals=set(hmm)
        if context:
            proposals|=self.candidates(s)|{w for w in self.personal if w in s}
            self.history_regions+=1
            self.history_chars+=len(s)
        @lru_cache(maxsize=None)
        def local(w):
            return self.paths(w)[0]
        ranked=[]
        for w in proposals:
            if len(w)<2 or not HAN.fullmatch(w) or self.prior.count(w):continue
            docs,left,right=self.raw_evidence(w) if context else (0,Counter(),Counter())
            diverse=len(left)>=2 and len(right)>=2
            if w not in hmm and not (docs>=2 and diverse):continue
            ref,parts=local(w)
            if len(parts)<2:continue
            # Compare a merge against its own split alternative. Penalize
            # merging common lexical units; fragmented rare characters are
            # cheaper to merge. Repeated templates do not imply words.
            fragile=sum(len(t)==1 and self.prior.count(t)<1500 for t in parts)
            common=sum(self.prior.count(t)>=1500 for t in parts)
            cost=1.5+.35*(len(parts)-1)+.65*common
            hmm_gain=1.2 if w in hmm else 0.
            frag_gain=min(1.5,.6*fragile)
            # Distinct raw contexts count, duplicates don't. Dominant
            # neighbor characters indicate a possible missing boundary.
            def diversity(c):
                if not c:return 0.
                z=sum(c.values())
                return 1-max(c.values())/z
            hist_gain=(log1p(docs)+2*(diversity(left)+diversity(right))
                       if docs>=2 and diverse else 0.)
            gain=hmm_gain+frag_gain+hist_gain-cost
            ranked.append((gain,w,ref+gain,docs,diverse))
        ranked=sorted(ranked,key=lambda t:(-t[0],t[1]))[:24]
        # A longer candidate must compete with its strongest *current*
        # decomposition, not only with an immutable character-level split.
        # The incremental merge evidence uses the weakest conditional
        # association across the competing decomposition's boundaries.
        # These are document-frequency log likelihood-ratio potentials,
        # not independently calibrated probabilities.
        extras={}
        evidence={}
        @lru_cache(maxsize=8192)
        def df(w):return self.raw_evidence(w)[0]
        total=len(set(self.history)) if context else 0
        family=FamilyEvidence(self.history) if context else None
        relations={}
        for gain,w,score,docs,diverse in sorted(ranked,key=lambda t:(len(t[1]),t[1])):
            ref,parts=local(w)
            best=[(-float("inf"),()) for _ in range(len(w)+1)]
            best[-1]=(0.,())
            for i in range(len(w)-1,-1,-1):
                opts=[]
                for j in range(i+1,len(w)+1):
                    if i==0 and j==len(w):continue
                    t=w[i:j];n=self.prior.count(t)
                    if t in extras:v=extras[t]
                    elif n or j==i+1:v=log(max(1,n))-log(self.prior.total)
                    else:continue
                    opts.append((v+best[j][0],(t,)+best[j][1]))
                if opts:best[i]=max(opts,key=lambda x:x[0])
            split,splitparts=best[0]
            # Only add a conditional bonus when a shorter historical proposal
            # already changes the strongest split. This avoids rewarding
            # every possible substring just for appearing frequently.
            conditional=0.
            if docs>=2 and diverse and split>ref+1e-8 and len(splitparts)>1:
                pos=0;ratios=[]
                for t in splitparts[:-1]:
                    pos+=len(t)
                    a,b=w[:pos],w[pos:]
                    ratios.append(log((docs+.5)*(total+1)/((df(a)+.5)*(df(b)+.5))))
                # Unit penalty and half-strength association are fixed before
                # the new evaluation; no tuning on its outcomes.
                conditional=.5*max(-4.,min(4.,min(ratios)))-1.
                # Bidirectional adjacency: weak evidence in either direction
                # restrains the extra gain. The existing corpus ratio remains
                # the reference, not an added independent document count.
                pos=0;direction=[]
                for t in splitparts[:-1]:
                    pos+=len(t)
                    rel=family.relation(w[:pos],w[pos:])
                    relations[(rel["a"],rel["b"])]=rel
                    direction.append(rel["merge_log_odds"])
                conditional+=.5*min(direction)
                score=max(score,split+conditional)
            extras[w]=score
            evidence[w]=dict(gain=score-ref,documents=docs,diverse=diverse,
                             conditional_gain=conditional,competing_split=list(splitparts))
        # Downward evidence is computed from parents even when those parents
        # do not occur in this query. Candidate parents must have raw support
        # in at least two documents and diverse outer contexts.
        for w in sorted(extras) if context else ():
            for a,b in sorted(family.extensions(w)):
                p=a+b
                docs,l,r=self.raw_evidence(p)
                if docs<2 or len(l)<2 or len(r)<2:continue
                if not (self.prior.count(a) or self.prior.count(b) or (a in extras and b in extras)):continue
                rel=family.relation(a,b)
                if rel["association"]>0:relations[(a,b)]=rel
        # Score all candidates against the same frozen raw family graph.
        # Downward adjustment affects unknown constituent candidates only;
        # do not overwrite the pretrained known-word prior.
        for w in extras:
            credit=family.child_credit(w,relations.values()) if context else 0.
            extras[w]+=credit
            evidence[w]["child_credit"]=credit
            evidence[w]["family_relations"]=[r for r in relations.values() if w in (r["a"],r["b"],r["parent"])]
        edges=[[] for _ in s]
        for i in range(len(s)):
            for j in range(i+1,min(len(s),i+self.prior.maxword)+1):
                w=s[i:j];n=self.prior.count(w)
                if n or j==i+1:edges[i].append((j,w,log(max(1,n))-log(self.prior.total)))
            for w,score in extras.items():
                if s.startswith(w,i):edges[i].append((i+len(w),w,score))
        # Top 8 paths plus exact partition sum over all lattice paths.
        n=len(s);dp=[[] for _ in range(n+1)];dp[n]=[(0.,())]
        beta=[NEG]*(n+1);beta[n]=0.
        for i in range(n-1,-1,-1):
            dp[i]=sorted([(v+tail,(w,)+path) for j,w,v in edges[i]
                          for tail,path in dp[j]],key=lambda x:(-x[0],x[1]))[:8]
            beta[i]=lse(v+beta[j] for j,w,v in edges[i])
        alpha=[NEG]*(n+1);alpha[0]=0.
        for i in range(n):
            for j,w,v in edges[i]:alpha[j]=lse((alpha[j],alpha[i]+v))
        masses={}
        for i in range(n):
            for j,w,v in edges[i]:
                if w in extras:masses[w]=max(masses.get(w,0.),exp(alpha[i]+v+beta[j]-beta[0]))
        confirmed={w:min(200,8*evidence[w]["documents"]) for w in dp[0][0][1]
                   if w in evidence and evidence[w]["documents"]>=3
                   and evidence[w]["diverse"] and masses.get(w,0.)>=.8}
        return dp[0],confirmed,context,evidence,masses

    def __init__(self,prior):
        super().__init__(prior)
        self.history_regions=0
        self.history_chars=0

    def regions(self,s):
        """Locate uncertain spans using only the frozen lexical prior.

        Rare singleton/word anchors may absorb nearby nominal constituents.
        Other ambiguous regions come from near-optimal local prior paths.
        Neither a fixed target word length nor historical occurrence counts
        decide where the trigger starts.
        """
        paths=self.paths(s)
        words=paths[0][1]
        offsets=[0]
        for w in words:offsets.append(offsets[-1]+len(w))
        def tag(w):
            return pseg.dt.word_tag_tab.get(w,"")
        def nominal(w):
            return tag(w).startswith("n") or (len(w)==1 and tag(w) in ("","x","g","j"))
        # A known multi-character word is not unfamiliar just because its
        # dictionary count is small. Unknown character clusters and disagreement
        # with a local HMM lexical proposal are stronger evidence.
        marks=set()
        anchors=set()
        for i,w in enumerate(words):
            if len(w)==1 and self.prior.count(w)==0:anchors.add(i)
            if i+1<len(words) and len(w)==len(words[i+1])==1:
                v=words[i+1]
                if (nominal(w) and nominal(v)) or (self.prior.count(w)<1500 and self.prior.count(v)<1500):
                    anchors.update((i,i+1))
        pos=0
        for w in jieba.lcut(s,HMM=True):
            end=pos+len(w)
            if len(w)>1 and not self.prior.count(w):
                touched=[i for i in range(len(words)) if offsets[i]<end and offsets[i+1]>pos]
                if len(touched)>1 or any(words[i]!=w for i in touched):
                    anchors.update(touched)
            pos=end
        for i in anchors:
            marks.add(i)
            # A noun compound may include a known nominal suffix or prefix.
            # Do not expand over a verb or grammatical particle.
            for direction in (-1,1):
                for k in range(1,4):
                    j=i+direction*k
                    if not 0<=j<len(words) or not nominal(words[j]):break
                    marks.add(j)
        # Only locally contested prior boundaries, not an entire sentence.
        # For known-only ambiguity allow comparison of existing lexical paths,
        # but not arbitrary historical new-word merges.
        best_cuts=set(offsets[1:-1])
        disputed=set()
        for score,ws in paths[1:]:
            if paths[0][0]-score>1.2:continue
            pos=0;cuts=set()
            for w in ws[:-1]:pos+=len(w);cuts.add(pos)
            for b in cuts^best_cuts:
                for i in range(len(words)):
                    if offsets[i]<=b<=offsets[i+1]:disputed.add(i)
        spans=[]
        i=0
        while i<len(words):
            if i not in marks and i not in disputed:
                i+=1;continue
            j=i+1
            while j<len(words) and ((j in marks)==(i in marks)) and (j in marks or j in disputed):j+=1
            spans.append((i,j,any(k in marks for k in range(i,j))))
            i=j
        return words,offsets,spans

    def expand_regions(self,s,words,offsets,regions):
        uncertain=[(a,b) for a,b,u in regions if u]
        if not uncertain:
            return words,offsets,regions
        graph=FamilyEvidence(self.history)
        # Work only from existing uncertain spans. Align the local text to
        # actual occurrences of anchors and extend along matching characters.
        # Distinct documents and diverse outer neighbors are required before
        # allowing a previously frozen boundary to become a candidate.
        lookup={o:i for i,o in enumerate(offsets)}
        marks={i for a,b in uncertain for i in range(a,b)}
        disputed={i for a,b,u in regions if not u for i in range(a,b)}
        for a,b in uncertain:
            anchors=sorted([(i,j) for i in range(a,b) for j in range(i+1,b+1)
                            if offsets[j]-offsets[i]>=2],
                           key=lambda p:(-(offsets[p[1]]-offsets[p[0]]),p))[:8]
            candidates=set()
            for i,j in anchors:
                l,r=offsets[i],offsets[j]
                w=s[l:r]
                for d,k,p in sorted(graph.occurrences(w))[:64]:
                    old=graph.docs[d][k]
                    x,y=l,r
                    z,t=p,p+len(w)
                    while x and z and s[x-1]==old[z-1]:
                        x-=1;z-=1
                    while y<len(s) and t<len(old) and s[y]==old[t]:
                        y+=1;t+=1
                    # Endpoints must respect the frozen prior segmentation.
                    # Restrict to the longest whole-token span inside the match.
                    starts=[o for o in offsets if x<=o<=l]
                    ends=[o for o in offsets if r<=o<=y]
                    if not starts or not ends:continue
                    u,v=min(starts),max(ends)
                    if u>=offsets[a] and v<=offsets[b]:continue
                    candidates.add((u,v))
            for u,v in sorted(candidates,key=lambda p:(-(p[1]-p[0]),p))[:24]:
                w=s[u:v]
                if self.prior.count(w):continue
                docs,left,right=self.raw_evidence(w)
                if docs>=2 and len(left)>=2 and len(right)>=2:
                    marks.update(range(lookup[u],lookup[v]))
        out=[];i=0
        while i<len(words):
            if i not in marks and i not in disputed:i+=1;continue
            j=i+1
            while j<len(words) and ((j in marks)==(i in marks)) and (j in marks or j in disputed):j+=1
            out.append((i,j,i in marks));i=j
        return words,offsets,out

    def lattice(self,s,context=True):
        # First compete with only the frozen dictionary and HMM.
        # No history method can be called by this stage.
        words,offsets,regions=self.regions(s)
        hmm=tuple(jieba.lcut(s,HMM=True))
        local={}
        pending=[]
        for a,b,unknown in regions:
            if not unknown:continue
            region=s[offsets[a]:offsets[b]]
            pure=self._region_lattice(region,False,hmm)
            local[a,b]=pure
            paths=pure[0]
            gap=paths[0][0]-paths[1][0] if len(paths)>1 else float("inf")
            # One strong complete unknown token can stand on its own.
            # A near tie or fragmented unknown region merits local history.
            if gap<=1.2 or len(paths[0][1])!=1 or self.prior.count(paths[0][1][0]):
                pending.append((a,b,True))
        if context and self.history and pending:
            _,_,expanded=self.expand_regions(s,words,offsets,pending)
            targets=[(a,b) for a,b,u in expanded if u]
        else:targets=[]
        # Overlay expanded unresolved ranges on the original regions. A
        # resolved range can only be reopened by aligned history from a
        # neighboring unresolved range, never by global scans.
        marks={i for a,b in targets for i in range(a,b)}
        unknowns={i for a,b,u in regions if u for i in range(a,b)}
        disputed={i for a,b,u in regions if not u for i in range(a,b)}
        spans=[];i=0
        def kind(i):
            return 3 if i in marks else 2 if i in unknowns else 1 if i in disputed else 0
        while i<len(words):
            k=kind(i);j=i+1
            while j<len(words) and kind(j)==k:j+=1
            spans.append((i,j,k));i=j
        paths=[(0.,())];confirmed={};evidence={};masses={};used=False
        def combine(ps):
            nonlocal paths
            paths=sorted([(a+b,x+y) for a,x in paths for b,y in ps],key=lambda x:(-x[0],x[1]))[:8]
        for a,b,k in spans:
            region=s[offsets[a]:offsets[b]]
            if k in (2,3):
                ps,c,u,e,m=(self._region_lattice(region,True,hmm) if k==3
                             else local.get((a,b)) or self._region_lattice(region,False,hmm))
                confirmed.update(c);evidence.update(e);masses.update(m);used|=u
                combine(ps)
            elif k==1:combine(self.paths(region))
            else:
                for w in words[a:b]:combine([(log(max(1,self.prior.count(w)))-log(self.prior.total),(w,))])
        chosen=set(paths[0][1])
        return paths,{w:v for w,v in confirmed.items() if w in chosen},used,evidence,masses

    def analyze(self,s,context=True):
        paths,confirmed,used,_,_=self.lattice(s,context)
        return paths,confirmed,used

    def cut(self,text,*,context=True,learn=False):
        if len(text)>MAX_TEXT:raise ValueError("text limit")
        out=[];new={};used=False
        for s in RUN.findall(text):
            if not HAN.fullmatch(s):out.append(s);continue
            for i in range(0,len(s),128):
                paths,confirmed,low,_,_=self.lattice(s[i:i+128],context)
                out.extend(paths[0][1]);new.update(confirmed);used|=low
        if learn:
            self.observations+=1;self.fallbacks+=int(used)
            self.history.append(text)
            # Confirmations are diagnostic, never an independent prior.
            # Contradictory evidence or expiry can revoke a confirmation.
            for w in list(self.personal):
                docs,l,r=self.raw_evidence(w)
                if docs<3 or len(l)<2 or len(r)<2 or (w in text and w not in out):
                    self.personal.pop(w,None)
            self.personal.update(new)
            self.personal=dict(sorted(self.personal.items(),key=lambda kv:(-kv[1],kv[0]))[:MAX_PERSONAL])
        return out
