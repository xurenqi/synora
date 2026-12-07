"""T2: contextual association evidence, isolated research only."""
from collections import Counter, defaultdict
from math import comb, isfinite


def fisher_upper(a, b, c, d):
    """One-sided exact test for positive association in a 2x2 table."""
    n = a+b+c+d
    k = a+c
    m = a+b
    if not n or not m or m==n:
        return 1.0
    return sum(comb(k,i)*comb(n-k,m-i) for i in range(max(a,0,m-(n-k)),min(k,m)+1))/comb(n,m)


class ContextMA:
    """One independently sampled cue/successor pair per observed segment.

    Context is supplied externally before observing the successor.
    No inferred context, persistence, or production interfaces.
    """
    def __init__(self, alpha=.05, min_support=3):
        if not isfinite(alpha) or not 0 < alpha < 1 or min_support < 1:
            raise ValueError("parameters")
        self.alpha, self.min_support = alpha, min_support
        self.rows = {}
        self.groups = defaultdict(list)

    def observe(self, owner, segment, context, cue, successor):
        if not all(isinstance(x,str) and x for x in (owner,segment,context,cue)):
            raise ValueError("invalid observation")
        targets = frozenset(successor)
        if not targets or any(not isinstance(x,str) or not x for x in targets):
            raise ValueError("invalid successor")
        key=(owner,segment)
        row=(context,cue,targets)
        if key in self.rows:
            if self.rows[key]!=row:
                raise ValueError("conflicting replay")
            return False
        self.rows[key]=row
        self.groups[owner,context].append((cue,targets))
        return True

    def predict(self, owner, context, cue, *, pooled=False):
        """Return only positive associations with support and corrected evidence.

        Exact-context retrieval abstains for unknown contexts. Pooled mode is
        an ablation, not an automatic fallback.
        """
        rows=(r for (o,_),group in self.groups.items() if o==owner for r in group) if pooled else self.groups.get((owner,context),())
        hit=Counter(); control=Counter(); n=m=0
        for source,targets in rows:
            if source==cue:
                n+=1;hit.update(targets)
            else:
                m+=1;control.update(targets)
        if n<self.min_support or m<self.min_support:
            return {}
        vocabulary=(set(hit)|set(control))-{cue}
        threshold=self.alpha/max(1,len(vocabulary))
        out={}
        for target in sorted(vocabulary):
            a,c=hit[target],control[target]
            if a<self.min_support or a/n<=c/m:
                continue
            p=fisher_upper(a,n-a,c,m-c)
            if p<=threshold:
                # Laplace-smoothed risk difference, bounded in [-1,1].
                effect=(a+1)/(n+2)-(c+1)/(m+2)
                if effect>0:
                    out[target]={"score":effect,"p":p,"support":a,
                                 "cue_count":n,"control_count":m}
        return out

    def recall(self, owner, context, cue, candidates, *, exclude=(),limit=3,pooled=False):
        """Associative channel only. Direct lexical retrieval remains separate.

        Candidates are (owner,ref,features); explicit exclusions are applied.
        Ownership field is not an authentication mechanism.
        """
        if not 1<=limit<=20:
            raise ValueError("limit")
        links=self.predict(owner,context,cue,pooled=pooled)
        excluded=set(exclude); results=[]
        for o,ref,features in candidates:
            if o!=owner or ref in excluded: continue
            terms=set(features)
            matches=sorted(terms & links.keys())
            if not matches: continue
            score=sum(links[t]["score"] for t in matches)/max(1,len(terms))
            results.append((ref,score,tuple(matches)))
        return sorted(results,key=lambda x:(-x[1],x[0]))[:limit]
