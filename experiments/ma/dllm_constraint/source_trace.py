"""Bounded last-hop attribution for research, not full logical proof.
The traced engine is a research copy of the production engine with observational
callbacks only. Exact conservation is tested. No production changes.
"""
import math, time
from collections import defaultdict
from unittest.mock import patch
import numpy as np
from rebuild.ma_runtime.m2_recall import DirectedGraph,BUDGET,recall
from rebuild.ma_runtime.m2_v3.scale_invariant import run_si_diffusion as original
from .traced_diffusion import run_si_diffusion

class Attribution:
    def __init__(self,graph,rows,day,seed_ids,init_w):
        assert len(rows)<=24, "research-only bound"
        self.by_parent=defaultdict(list)
        self.words=graph.words
        seen=set()
        by_id={r["id"]:r for r in rows}
        for ref,terms in self.words.items():
            r=by_id[ref];p=r["parent"]
            if p in seen and terms:
                weight=2**(-(day-r["day"])/30)/len(terms)
                for u in self.words[p]:
                    self.by_parent[u].append((ref,set(terms),weight))
            seen.add(ref)
        self.edge_cache={}
        k=len(seed_ids)
        self.state={}
        for i,u in enumerate(seed_ids):
            v=np.zeros(k);v[i]=init_w[i]
            self.state[u]={None:v}
        self.integrated=defaultdict(dict)
        self.error=0.;self.max_sources=0;self.allocations=0
    @staticmethod
    def add(dst,key,value):
        if key in dst:dst[key]+=value
        else:dst[key]=value.copy()
    def begin(self,stay):
        self.arrivals={u:{r:stay*v for r,v in src.items()} for u,src in self.state.items()}
    def edge(self,u,v,coeff,vec):
        key=(u,v)
        if key not in self.edge_cache:
            contributions=[(r,w) for r,terms,w in self.by_parent.get(u,[]) if v in terms]
            total=sum(w for r,w in contributions);assert total>0
            self.edge_cache[key]=[(r,w/total) for r,w in contributions]
        a=np.asarray(vec)*coeff
        dst=self.arrivals.setdefault(v,{})
        for r,frac in self.edge_cache[key]:
            self.add(dst,r,a*frac);self.allocations+=1
    def finish(self,state,seed_set):
        nxt={}
        for u,vec in state.items():
            target=np.asarray(vec)
            src=self.arrivals[u]
            raw=sum(src.values())
            # Uniform resonance and damping preserve relative row allocation.
            ratios=np.divide(target,raw,out=np.zeros_like(target),where=raw>0)
            projected={r:v*ratios for r,v in src.items()}
            self.error=max(self.error,float(np.max(np.abs(sum(projected.values())-target))))
            assert np.allclose(sum(projected.values()),target,rtol=1e-10,atol=1e-12)
            self.max_sources=max(self.max_sources,len(projected))
            nxt[u]=projected
            if u not in seed_set:
                for r,v in projected.items():self.add(self.integrated[u],r,v)
        self.state=nxt

def observe(rows,raw,query,day,encoder,eligible,excluded):
    started=time.perf_counter()
    graph=DirectedGraph(rows,raw,day,query)
    seeds=graph.seeds
    if len({graph.families[w] for w,_ in seeds})<2:
        return None
    vs=encoder.encode([w for w,_ in seeds]);sim=vs@vs.T
    for i,(u,_) in enumerate(seeds):
        for j,(v,_) in enumerate(seeds):
            graph.sim[u,v]=max(0.,min(1.,float(sim[i,j])))
    seed_ids,weights,_,D=graph.compute_gram_and_init(seeds)
    observer=Attribution(graph,rows,day,seed_ids,weights)
    args=dict(delta=.5,eta=.38,gamma=1.8,beta=.05,rho_cap=.55,budget=BUDGET)
    base=original(graph,seeds,**args)
    traced=run_si_diffusion(graph,seeds,observer=observer,**args)
    assert base.scores==traced.scores and base.node_sources==traced.node_sources
    for key in ("steps","edge_traversals","max_active_nodes","resonance_events"):
        assert getattr(base,key)==getattr(traced,key),key
    for w,v in traced.node_sources.items():
        assert np.allclose(sum(observer.integrated[w].values()),v,rtol=1e-10,atol=1e-12)
    rowscores=[]
    for ref,terms in graph.words.items():
        if ref in excluded or ref not in eligible:continue
        den=math.sqrt(max(1,len(terms)))
        score=sum(base.scores.get(w,0.)*graph.idf[w] for w in terms)/den
        if score<=0 or not math.isfinite(score):continue
        vector=np.zeros(len(seeds))
        global_vec=np.zeros(len(seeds))
        for w in terms:
            wt=graph.idf[w]/den
            if w in traced.node_sources:global_vec+=wt*np.asarray(traced.node_sources[w])
            src=observer.integrated.get(w,{}).get(ref)
            if src is not None:vector+=wt*src
        mass=float(vector.sum())
        assert mass<=score+1e-10
        # Same destination-row last-hop arrival, NOT proof the entire path stayed
        # in a single event or that the historical assertion answers the query.
        purity=float(vector@np.asarray(D)@vector/mass**2) if mass>0 else 0.
        global_mass=float(global_vec.sum())
        global_purity=float(global_vec@np.asarray(D)@global_vec/global_mass**2) if global_mass>0 else 0.
        rowscores.append(dict(ref=ref,score=score,bound_mass=mass,
            bound_purity=purity,global_purity=global_purity,
            bound_resonance=mass*(1+min(purity,.55)*1.8),
            fraction=mass/score))
    rowscores.sort(key=lambda x:(-x["score"],x["ref"]))
    return dict(rows=rowscores,steps=traced.steps,edges=traced.edge_traversals,
      conservation_error=observer.error,allocations=observer.allocations,
      max_sources=observer.max_sources,ms=(time.perf_counter()-started)*1000)
