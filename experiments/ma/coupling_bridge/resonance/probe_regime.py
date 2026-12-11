"""Fixed-seed controlled directional graph experiment, not natural-history benchmark.
Use original sandbox and integrated bridge on PYTHONPATH. No production data.
"""
import json, math, random, sys
from collections import defaultdict
from directed_bridge import run, prepare, DirectedMA
from evaluate_joint import FROZEN
from evaluate_native import preserve_attenuation, append_distinct


def fixture(seed, kind, k=2):
    rng=random.Random(seed)
    weights=defaultdict(float); nodes=set(); targets=set(); docs=[]
    def edge(a,b,w):
        weights[a,b]+=w;nodes.update((a,b))
    def doc(n,target=False):
        nodes.add(n);docs.append(n)
        if target:targets.add(n)
    # Two independent branches, variable path lengths, and competing individual
    # distractors. Negative control shares a nonspecific hub, no gold answer.
    seeds=[]
    for i in range(k):
        a=f's{i}';p=f'p{i}';d=f'd{i}';e=f'e{i}';nodes.add(a)
        seeds.append(dict(node=a,weight=1.,family=i))
        edge(a,p,rng.uniform(2,6));edge(a,d,rng.uniform(3,9));edge(d,e,rng.uniform(3,8));doc(e)
        if kind=='single' and i==0:
            edge(p,'relay',rng.uniform(4,9))
        elif kind=='converge' or kind=='hubtrap':
            if i%2:
                edge(p,f'long{i}',rng.uniform(5,10));edge(f'long{i}','join',rng.uniform(3,7))
            else:edge(p,'join',rng.uniform(3,7))
        else:edge(p,f'local{i}',rng.uniform(3,7));doc(f'local{i}')
        if kind in ('hubtrap','negative'):
            edge(a,'hub',rng.uniform(1,5));edge(p,'hub',rng.uniform(1,4))
        for j in range(3):edge(p,f'noise{rng.randrange(30)}',rng.uniform(.3,1.7))
    if kind in ('converge','hubtrap'):
        edge('join','relay',rng.uniform(5,10));edge('relay','goal',rng.uniform(5,10));doc('goal',True)
        edge('join','side',rng.uniform(.5,2));doc('side')
    elif kind=='single':
        edge('relay','goal',rng.uniform(5,10));doc('goal',True)
    if kind in ('hubtrap','negative'):
        # Shared generic hub can receive many independent sources but its
        # descendants are not answers. Many outbound edges dilute its output.
        edge('hub','generic',rng.uniform(3,7));doc('generic')
        for j in range(15):edge('hub',f'noise{j}',rng.uniform(.5,3))
    for j in range(30):
        edge(f'noise{j}',f'noise{(j+1)%30}',rng.uniform(.4,2))
        edge(f'noise{j}',f'noise{rng.randrange(30)}',rng.uniform(.3,2))
        if j%5==0:doc(f'noise{j}')
    # Same effective MA_P denominator and .7 cap; all terms equal IDF to
    # isolate propagation rather than manufacture a rare-target advantage.
    sums=defaultdict(float)
    for (a,b),w in weights.items():sums[a]+=w
    packet=dict(schema=1,nodes=[dict(node=n,idf=1.,df=1) for n in sorted(nodes)],edges=[dict(source=a,target=b,weight=.7*w/(sums[a]+2)) for (a,b),w in sorted(weights.items())],seeds=[],candidates=[dict(ref=n,terms=[n]) for n in sorted(set(docs))])
    return packet,seeds,targets


def run_suite():
    kinds=('single','converge','hubtrap','negative')
    cases=[(kind,*fixture(61212000+1000*i+j,kind)) for i,kind in enumerate(kinds) for j in range(30)]
    settings=[(.5,.03,.0015),(1,.03,.0015),(2,.03,.0015),(4,.03,.0015),(1,0,.0015),(1,.03,.00075),(1,.03,.000375),(1,.03,0),(1,.1,.000375),(1,.3,.000375)]
    rows=[]
    for scale,beta,theta in settings:
        for gamma in (0,.65):
            metrics={k:dict(top1=0,r3=0,nonempty=0,edges=0,hub_top1=0) for k in kinds}
            for kind,p,seeds,targets in cases:
                s=[{**x,'weight':x['weight']*scale/len(seeds)} for x in seeds]
                rank,res,_=run(p,s,budget='raw',**dict(FROZEN,gamma=gamma,beta=beta,theta=theta));ids=[a for a,_ in rank];m=metrics[kind]
                m['top1']+=bool(set(ids[:1])&targets);m['r3']+=bool(set(ids[:3])&targets);m['nonempty']+=bool(ids);m['edges']+=res.edge_traversals;m['hub_top1']+=ids[:1]==['generic']
            rows.append(dict(scale=scale,beta=beta,theta=theta,gamma=gamma,metrics=metrics))
    # Separate number of independent sources from total energy. Same generated
    # graph for every query at a given k, fixed amplitude vs fixed per-source.
    quantity=[]
    for k in (1,2,4,8):
        for budget in ('fixed_total','fixed_per_source'):
            for gamma in (0,.65):
                metrics=dict(top1=0,r3=0,edges=0,events=0)
                for j in range(30):
                    p,seeds,targets=fixture(61219000+j,'converge',k=k)
                    s=[{**x,'weight':1/k if budget=='fixed_total' else .5} for x in seeds]
                    rank,res,_=run(p,s,budget='raw',**dict(FROZEN,gamma=gamma,theta=.000375));ids=[a for a,_ in rank]
                    metrics['top1']+=bool(set(ids[:1])&targets);metrics['r3']+=bool(set(ids[:3])&targets);metrics['edges']+=res.edge_traversals;metrics['events']+=res.resonance_events
                quantity.append(dict(k=k,budget=budget,gamma=gamma,**metrics))
    return dict(n_per_kind=30,regimes=rows,quantity=quantity)


def old_regression(path):
    data=json.load(open(path,encoding='utf-8'));graph=data['expanded'];out=[]
    for scale,beta,theta in [(s,.03,.0015) for s in (.5,1,2,4)]+[(1,0,.0015),(1,.03,.00075),(1,.03,.000375),(1,.03,0)]:
        for gamma in (0,.65):
            hit=deep=neg=edges=0
            for c in data['cases']:
                seeds=[{**x,'weight':x['weight']*scale} for x in preserve_attenuation(graph,c['seeds'])];sim={(a,b):v for a,b,v in c['similarities']}
                scores,r,_=run(graph,seeds,budget='raw',similarities=sim,**dict(FROZEN,gamma=gamma,beta=beta,theta=theta));base=c['native']['tagged'];rank=append_distinct(base,[x for x,_ in scores if x not in c['visible']]);h=bool(set(rank)&set(c['targets']));hit+=h;deep+=h and c['id']<8;neg+=len(set(rank)-set(base)) if not c['targets'] else 0;edges+=r.edge_traversals
            out.append(dict(scale=scale,beta=beta,theta=theta,gamma=gamma,hit=hit,deep=deep,negative_extra=neg,edges=edges))
    return out

if __name__=='__main__':
    data=run_suite();data['old_regression']=old_regression(sys.argv[1]);print(json.dumps(data,ensure_ascii=False,indent=2))
