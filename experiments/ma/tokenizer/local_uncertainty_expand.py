"""Expand only an already-uncertain region when raw evidence supports
a longer span. Frozen outside boundaries are not searched independently.
"""
from local_uncertainty import LocalFamilyCompetition
from family_evidence import FamilyEvidence
from collections import defaultdict

class ExpandingLocalCompetition(LocalFamilyCompetition):
    def regions(self,s):
        words,offsets,regions=super().regions(s)
        uncertain=[(a,b) for a,b,u in regions if u]
        if not uncertain or not self.history:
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
