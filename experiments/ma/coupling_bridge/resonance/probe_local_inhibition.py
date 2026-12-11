"""Exploratory topology-dependent resonance inhibition; original algorithm unchanged on disk.
No claims about semantic relevance or real serving accuracy. Same graph, budget,
rank projection, and other parameters for all treatments. Deliberate reversal
control makes the correct junction broad and the generic hub narrow.
"""
import inspect,json,math,random
from collections import defaultdict
import algorithms
from directed_bridge import DirectedMA,prepare,project,run
from evaluate_joint import FROZEN
from probe_regime import fixture

src=inspect.getsource(algorithms.run_m2_coupled)
needle='boost_scale += gamma * (psi_r / a_u)'
assert src.count(needle)==1
scope=dict(vars(algorithms))
exec(src.replace(needle,'boost_scale += gamma * local_gate[u] * (psi_r / a_u)'),scope)
local_run=scope['run_m2_coupled']

def rank(p,c,exponent,gamma):
    seeds,families,_=prepare(p,c,'raw');g=DirectedMA(p,families)
    gate={}
    for u,edges in g.norm_adj.items():
        tot=sum(w for _,w in edges)
        h=sum((w/tot)**2 for _,w in edges) if tot else 1.
        gate[u]=h**exponent
    scope['local_gate']=gate
    r=local_run(g,seeds,**dict(FROZEN,gamma=gamma,theta=.000375))
    return project(p,r.scores),r

def reverse(p,seed):
    # The false generic bridge is now narrow, the correct relay broad. No
    # semantic label is supplied to the algorithm. This exposes the limitation
    # of degree/concentration as a proxy for association specificity.
    p={**p,'edges':[dict(e) for e in p['edges'] if e['source'] not in ('hub','join')]}
    rng=random.Random(seed)
    groups={'hub':[('generic',7.)],'join':[('relay',7.)]+[(f'noise{i}',rng.uniform(.5,3)) for i in range(15)]}
    for a,es in groups.items():
        denom=sum(w for _,w in es)+2
        p['edges'].extend(dict(source=a,target=b,weight=.7*w/denom) for b,w in es)
    return p

out=[]
for kind in ('converge','hubtrap','reverse'):
    cases=[]
    for i in range(30):
        p,c,t=fixture(61239000+i,'hubtrap' if kind=='reverse' else kind,k=4)
        if kind=='reverse':p=reverse(p,61249000+i)
        c=[{**x,'weight':.25} for x in c];cases.append((p,c,t))
    for gamma,exp in ((0,0),(.65,0),(.65,.5),(.65,1)):
        m=dict(top1=0,r3=0,hub_top1=0,edges=0,events=0)
        for p,c,t in cases:
            scored,res=rank(p,c,exp,gamma)
            if exp==0:
                orig,r,_=run(p,c,budget='raw',**dict(FROZEN,gamma=gamma,theta=.000375))
                assert scored==orig and r.edge_traversals==res.edge_traversals
            ids=[r for r,_ in scored];m['top1']+=bool(set(ids[:1])&t);m['r3']+=bool(set(ids[:3])&t);m['hub_top1']+=ids[:1]==['generic'];m['edges']+=res.edge_traversals;m['events']+=res.resonance_events
        out.append(dict(kind=kind,gamma=gamma,exponent=exp,**m))
print(json.dumps(out,indent=2))
