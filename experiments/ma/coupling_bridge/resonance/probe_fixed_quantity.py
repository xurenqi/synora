"""Same-graph paired source-count and generic hub ablation, no new mechanism."""
import json
from probe_regime import fixture
from directed_bridge import run
from evaluate_joint import FROZEN

out=[]
for kind in ('converge','hubtrap'):
 graphs=[fixture(61229000+i,kind,k=8) for i in range(30)]
 for k in (1,2,4,8):
  for budget in ('fixed_total','fixed_per_source'):
   for gamma in (0,.65):
    m=dict(top1=0,r3=0,hub_top1=0,edges=0,events=0)
    for p,s,t in graphs:
     ss=[{**x,'weight':1/k if budget=='fixed_total' else .5} for x in s[:k]]
     ranked,res,_=run(p,ss,budget='raw',**dict(FROZEN,gamma=gamma,theta=.000375));ids=[r for r,_ in ranked]
     m['top1']+=bool(set(ids[:1])&t);m['r3']+=bool(set(ids[:3])&t);m['hub_top1']+=ids[:1]==['generic'];m['edges']+=res.edge_traversals;m['events']+=res.resonance_events
    out.append(dict(kind=kind,k=k,budget=budget,gamma=gamma,**m))
print(json.dumps(out,indent=2))
