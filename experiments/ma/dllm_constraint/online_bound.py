"""Research-only online source coherence, with unchanged propagation budgets.

For y=sum_r y_r, rho_local=sum_g y_g^T D y_g / ||y||_1^2.
D is nonnegative. Cross-source terms are removed only from the resonance
bonus, not from diffusion itself. A fixed half mixture preserves broad
association. Last-hop labels do not prove the whole path or logical truth.
"""
import math,time
import numpy as np
from rebuild.ma_runtime.m2_recall import DirectedGraph,BUDGET
from rebuild.ma_runtime.m2_v3.scale_invariant import run_si_diffusion as original
from .traced_diffusion import run_si_diffusion
from .source_trace import Attribution

def coherent_purity(sources,groups,D,total):
    if total<=0:return 0.
    grouped={}
    for ref,vec in sources.items():
        if ref is None:continue  # unknown seed origin is not verified evidence
        key=groups.get(ref,ref)
        Attribution.add(grouped,key,np.asarray(vec,dtype=float))
    matrix=np.asarray(D)
    # Normalize before quadratic products, avoiding overflow on scaling.
    return float(sum((v/total)@matrix@(v/total) for v in grouped.values()))

def roots(rows):
    parents={r["id"]:r["parent"] for r in rows}
    result={}
    for ref in parents:
        seen=set();cur=ref
        while parents.get(cur) in parents and cur not in seen:
            seen.add(cur);cur=parents[cur]
        if cur in seen:raise ValueError("cyclic fixture")
        result[ref]=cur
    return result

def variant(rows,raw,query,day,encoder,eligible,excluded,*,mode):
    started=time.perf_counter()
    graph=DirectedGraph(rows,raw,day,query)
    seeds=graph.seeds
    diag=dict(state="insufficient_seeds",seeds=len(seeds),edges=0,nodes=0,steps=0,events=0,offered=0)
    if len({graph.families[w] for w,_ in seeds})<2:return [],diag
    vs=encoder.encode([w for w,_ in seeds]);sim=vs@vs.T
    for i,(u,_) in enumerate(seeds):
        for j,(v,_) in enumerate(seeds):
            graph.sim[u,v]=max(0.,min(1.,float(sim[i,j])))
    args=dict(delta=.5,eta=.38,gamma=1.8,beta=.05,rho_cap=.55,budget=BUDGET)
    if mode=="plain":
        args["gamma"]=0.
        result=original(graph,seeds,**args)
    else:
        if mode not in ("row_half","root_half"):raise ValueError(mode)
        ids,weights,_,_=graph.compute_gram_and_init(seeds)
        observer=Attribution(graph,rows,day,ids,weights)
        groups={} if mode=="row_half" else roots(rows)
        removed=[]
        def resonance(u,vec,total,D,rho):
            local=coherent_purity(observer.arrivals[u],groups,D,total)
            assert -1e-12<=local<=rho+1e-10,(local,rho)
            value=.5*rho+.5*min(rho,max(0.,local))
            removed.append(rho-value)
            return value
        result=run_si_diffusion(graph,seeds,observer=observer,resonance=resonance,**args)
        for w,v in result.node_sources.items():
            assert np.allclose(sum(observer.integrated[w].values()),v,rtol=1e-10,atol=1e-12)
        diag.update(conservation_error=observer.error,allocations=observer.allocations,
                    rho_removed_mean=sum(removed)/max(1,len(removed)),max_sources=observer.max_sources)
    assert result.max_active_nodes<=48 and result.edge_traversals<=2000 and result.steps<=10
    scored=[]
    for ref,terms in graph.words.items():
        if ref in excluded or ref not in eligible:continue
        score=sum(result.scores.get(w,0.)*graph.idf[w] for w in terms)/math.sqrt(max(1,len(terms)))
        if score>0 and math.isfinite(score):scored.append((ref,score))
    scored.sort(key=lambda x:(-x[1],x[0]))
    diag.update(state="completed",edges=result.edge_traversals,nodes=result.max_active_nodes,
        steps=result.steps,events=result.resonance_events,offered=min(2,len(scored)),
        ms=(time.perf_counter()-started)*1000,peak_energy_ratio=result.peak_energy_ratio)
    return scored[:2],diag
