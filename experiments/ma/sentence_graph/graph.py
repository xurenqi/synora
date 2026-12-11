"""Read-only word/message heterogeneous graph, isolated research.
A semantic edge is not a fact or a second independent historical source.
All inputs must be the same validated owner-scoped history snapshot.
"""
import math
import json
from collections import defaultdict
import numpy as np

def message_id(ref):
    return '@message:'+json.dumps(ref,ensure_ascii=False)

def augment(packet, refs, vectors, *, semantic=True, k=2, minimum=.72):
    if not 1<=k<=4 or not 0<minimum<1 or len(refs)>256:raise ValueError('budget')
    candidates=packet['candidates']; expected=[c['ref'] for c in candidates]
    if list(refs)!=expected or len(set(refs))!=len(refs):raise ValueError('history alignment')
    v=np.asarray(vectors,dtype=np.float32)
    if v.ndim!=2 or len(v)!=len(refs) or not np.isfinite(v).all():raise ValueError('vectors')
    if not np.allclose(np.linalg.norm(v,axis=1),1,atol=1e-4):raise ValueError('normalization')
    ids=[message_id(r) for r in refs]; known={x['node'] for x in packet['nodes']}
    if known.intersection(ids):raise ValueError('node collision')
    idf={x['node']:x['idf'] for x in packet['nodes']}
    original=defaultdict(list); incidence=defaultdict(list)
    for e in packet['edges']:original[e['source']].append((e['target'],e['weight']))
    for c,node in zip(candidates,ids):
        terms=list(dict.fromkeys(c['terms']))
        if any(t not in known for t in terms):raise ValueError('unknown term')
        for term in terms:
            incidence[term].append((node,1.))
            incidence[node].append((term,idf[term]))
    sim=np.clip(v@v.T,-1,1)
    neighbors=[]
    for i in range(len(ids)):
        neighbors.append(sorted((j for j in range(len(ids)) if i!=j and sim[i,j]>=minimum),key=lambda j:(-float(sim[i,j]),refs[j]))[:k])
    semantic_edges=defaultdict(list)
    if semantic:
        for i,js in enumerate(neighbors):
            for j in js:
                if i in neighbors[j]:
                    semantic_edges[ids[i]].append((ids[j],float(sim[i,j])))
    def allocate(group,budget,kind,source):
        total=sum(w for _,w in group)
        return [dict(source=source,target=t,weight=w*budget/total,kind=kind) for t,w in group if w>0] if total>0 else []
    edges=[]
    # Do not add unbounded outgoing mass to the original MA graph.
    for node in sorted(known):
        links=incidence[node]
        scale=.8 if links else 1.
        edges.extend(dict(source=node,target=t,weight=w*scale,kind='observed_ma') for t,w in original[node])
        edges+=allocate(links,.14,'observed_membership',node)
    for node in ids:
        # Same incidence budget in both graph ablations; semantic links add
        # at most .14 and never stand for an observed experience.
        edges+=allocate(incidence[node],.56,'observed_membership',node)
        edges+=allocate(semantic_edges[node],.14,'semantic_hypothesis',node)
    return {**packet,'nodes':packet['nodes']+[dict(node=n,idf=1.,df=1,kind='message',ref=r) for n,r in zip(ids,refs)],'edges':edges,
            'semantic_pairs':[(refs[i],refs[j],float(sim[i,j])) for i,js in enumerate(neighbors) for j in js if semantic and i<j and i in neighbors[j]]}

def propagate(packet,seeds,*,steps=6,frontier=80,edge_budget=4000):
    """Same deterministic bounded linear walk for all graph treatments.
    Seed distribution is shared. This is not the M2 algorithm.
    """
    adj=defaultdict(list)
    for e in packet['edges']:adj[e['source']].append((e['target'],e['weight']))
    for links in adj.values():links.sort(key=lambda x:(-x[1],x[0]))
    mass=defaultdict(float);active=dict(seeds);count=0
    for node,w in active.items():mass[node]+=w
    for _ in range(steps):
        nxt=defaultdict(float)
        for u,a in sorted(active.items(),key=lambda x:(-x[1],x[0]))[:frontier]:
            for v,w in adj[u]:
                if count>=edge_budget:break
                count+=1;nxt[v]+=a*w
            if count>=edge_budget:break
        active=dict(sorted(nxt.items(),key=lambda x:(-x[1],x[0]))[:frontier])
        for u,a in active.items():mass[u]+=a
        if not active or count>=edge_budget:break
    return mass,count

def project(packet,mass):
    idf={n['node']:n['idf'] for n in packet['nodes']}
    return sorted(((c['ref'],sum(mass.get(t,0)*idf[t] for t in c['terms'])/math.sqrt(max(1,len(c['terms'])))+mass.get(message_id(c['ref']),0)) for c in packet['candidates']),key=lambda x:(-x[1],x[0]))
