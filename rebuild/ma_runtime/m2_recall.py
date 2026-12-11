"""Budgeted supplemental v3 recall. The existing owner-scoped MA packet
is the only input graph. No persistent index, model API, or new fact creation.
"""
import math
from collections import Counter, defaultdict
from .m2_v3.scale_invariant import BudgetConfig, run_si_diffusion

MAX_SEEDS=24
BUDGET=BudgetConfig(max_steps=10,max_active_nodes=48,max_edge_traversals=2000,
                    reserve_ratio=.5,tau_rel=1e-5)

def _occurrences(text,word):
    start=0
    while True:
        i=text.find(word,start)
        if i<0:return
        yield (i,i+len(word))
        start=i+1

def _families(query,words):
    """Only collapse constituents with no independent literal occurrence.
    Current production lexical cues lack full typed-label spans. This narrow
    local grouping is not a substitute for the frozen label lifecycle.
    """
    parent={w:w for w in words}
    def root(w):
        while parent[w]!=w:w=parent[w]
        return w
    text=query.casefold()
    spans={w:list(_occurrences(text,w.casefold())) for w in words}
    for a in words:
        for b in words:
            if len(a)>=len(b) or a not in b or not spans[a]:continue
            if all(any(x<=i and j<=y for x,y in spans[b]) for i,j in spans[a]):
                parent[root(a)]=root(b)
    return {w:root(w) for w in words}

class _LazyEdges:
    def __init__(self,children):
        self.children=children
        self.cache={}
    def __getitem__(self,u):
        if u not in self.cache:
            pairs=defaultdict(float);count=0.
            for terms,w in self.children.get(u,()):
                count+=w
                for v in terms:pairs[v]+=w/len(terms)
            self.cache[u]=sorted(((v,.7*c/(count+2)) for v,c in pairs.items() if c>0),
                                 key=lambda x:(-x[1],x[0]))
        return self.cache[u]

class DirectedGraph:
    def __init__(self,rows,raw,day,query):
        if len(rows)>512:raise ValueError("history budget")
        by_id={r["id"]:r for r in rows if r["day"]<=day}
        # Native bridge returns cues in its exact sorted row order.
        ids=[i for i in raw["cuesByRow"] if i in by_id]
        if len(ids)!=len(by_id):raise ValueError("incomplete cues")
        self.words={i:list(dict.fromkeys(raw["cuesByRow"][i])) for i in ids}
        if any(len(w)>32 for w in self.words.values()):raise ValueError("cue budget")
        df=Counter(w for ws in self.words.values() for w in ws)
        self.idf={w:math.log((len(ids)+1)/(n+.5)) for w,n in df.items()}
        children=defaultdict(list);seen=set()
        for i in ids:
            r=by_id[i];p=r["parent"];terms=self.words[i]
            if p in seen and terms:
                w=2**(-(day-r["day"])/30)
                for x in self.words[p]:children[x].append((terms,w))
            seen.add(i)
        self.norm_adj=_LazyEdges(children)
        q=[w for w in dict.fromkeys(raw["results"][0]["cues"]) if w in df]
        self.families=_families(query,q)
        groups=defaultdict(list)
        for w in q:groups[self.families[w]].append(w)
        weights={}
        for members in groups.values():
            total=sum(self.idf[w] for w in members)
            cap=max(self.idf[w] for w in members)
            for w in members:weights[w]=self.idf[w]*cap/total
        # Choose one representative per family before secondary constituents.
        # At most 24 initial channels -> floor(24/K) reserved slots, hard <=48.
        order=sorted(weights,key=lambda w:(-weights[w],w))
        first=[];rest=[];used=set()
        for w in order:
            f=self.families[w]
            (rest if f in used else first).append(w);used.add(f)
        self.seeds=[(w,weights[w]) for w in (first+rest)[:MAX_SEEDS]]
        self.sim={}
    def compute_gram_and_init(self,seeds,use_gram=True,tau_syn=.78):
        ids=[w for w,_ in seeds];weights=[v for _,v in seeds];k=len(ids)
        G=[[float(i==j) for j in range(k)] for i in range(k)]
        D=[[0.]*k for _ in ids]
        for i,u in enumerate(ids):
            redundancy={}
            for j,v in enumerate(ids):
                if i==j or self.families[u]==self.families[v]:continue
                sim=self.sim.get((u,v),0.) if use_gram else 0.
                sim=sim if sim>=tau_syn else 0.
                G[i][j]=sim;D[i][j]=1.-sim
                f=self.families[v];redundancy[f]=max(redundancy.get(f,0.),sim*sim)
            weights[i]/=1.+sum(redundancy.values())
        return ids,weights,G,D

def recall(rows,raw,query,day,encoder,eligible,excluded):
    graph=DirectedGraph(rows,raw,day,query)
    seeds=graph.seeds
    diag=dict(state="insufficient_seeds",seeds=len(seeds),edges=0,nodes=0,steps=0,events=0,offered=0)
    if len({graph.families[w] for w,_ in seeds})<2:return [],diag
    vs=encoder.encode([w for w,_ in seeds])
    sim=vs@vs.T
    for i,(u,_) in enumerate(seeds):
        for j,(v,_) in enumerate(seeds):
            graph.sim[u,v]=max(0.,min(1.,float(sim[i,j])))
    result=run_si_diffusion(graph,seeds,delta=.5,eta=.38,gamma=1.8,beta=.05,
                            rho_cap=.55,budget=BUDGET)
    if result.max_active_nodes>48 or result.edge_traversals>2000 or result.steps>10:
        raise ValueError("propagation budget exceeded")
    diag.update(state="completed",edges=result.edge_traversals,nodes=result.max_active_nodes,
                steps=result.steps,events=result.resonance_events,ms=round(result.elapsed_ms,2))
    scored=[]
    for ref,terms in graph.words.items():
        if ref in excluded or ref not in eligible:continue
        score=sum(result.scores.get(w,0.)*graph.idf[w] for w in terms)/math.sqrt(max(1,len(terms)))
        if score<=0 or not math.isfinite(score):continue
        scored.append((ref,score))
    scored.sort(key=lambda x:(-x[1],x[0]))
    diag["offered"]=min(2,len(scored))
    return scored[:2],diag
