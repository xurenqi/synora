"""Frozen-parameter stress probe on new synthetic MA-style directed graphs.
Not a real-history benchmark or blind independent validation.
"""
from collections import Counter, defaultdict
import math
import random
from directed_bridge import run, project, prepare, DirectedMA
from test_directed_bridge import FROZEN


def fixture(seed, category):
    rng = random.Random(seed)
    rows = []
    def relation(a, b, n):
        for _ in range(n):
            rows.extend([(a,None),(b,len(rows))])
    if category=='relay':
        for a,b in [('a','x'),('b','x'),('x','y'),('y','target')]:
            relation(a,b,rng.randint(3,15))
        relation('a','d1',rng.randint(2,14));relation('b','d2',rng.randint(2,14))
        for d in ['d1','d2']:relation(d,d+'end',rng.randint(1,12))
        targets={'target'}
    else:
        relation('a','target',rng.randint(2,12));relation('b','trap',rng.randint(3,15))
        relation('c','trap',rng.randint(3,15));relation('d','trap',rng.randint(3,15))
        targets={'target'}
    for i in range(15):
        relation('noise'+str(i),'noise'+str((i+1)%15),rng.randint(1,3))
    # One term per synthetic row, all same day; exact existing MA index count/pair rule.
    df=Counter(w for w,_ in rows);count=Counter();pairs=Counter()
    for b,p in rows:
        if p is not None:
            a=rows[p][0];count[a]+=1;pairs[a,b]+=1
    idf={w:math.log((len(rows)+1)/(d+.5)) for w,d in df.items()}
    cs=['target','d1','d2','d1end','d2end'] if category=='relay' else ['target','trap']
    q=['a','b'] if category=='relay' else ['a','b','c','d']
    # Candidate inputs in the second category: b/c/d are alternative readings of one span.
    candidates=[dict(value=w,weight=(.5 if category=='relay' else .7 if w=='a' else .1),family=(i if category=='relay' else int(w!='a'))) for i,w in enumerate(q)]
    p=dict(schema=1,nodes=[dict(node=w,idf=v,df=df[w]) for w,v in idf.items()],edges=[dict(source=a,target=b,weight=.7*n/(count[a]+2)) for (a,b),n in pairs.items()],seeds=[dict(node=w,weight=idf[w]/sum(idf[x] for x in q)) for w in q],candidates=[dict(ref=w,terms=[w]) for w in cs])
    return p,candidates,targets


def linear2(packet):
    seeds,_,_=prepare(packet)
    active=mass=dict(seeds)
    mass=mass.copy(); g=DirectedMA(packet)
    for _ in range(2):
        nxt=defaultdict(float)
        for a,w in active.items():
            for b,c in g.norm_adj[a]:nxt[b]+=w*c
        active=nxt
        for w,v in active.items():mass[w]=mass.get(w,0)+v
    return project(packet,mass)


def main():
    for cat in ('relay','overlap'):
        metrics=defaultdict(list)
        for i in range(40):
            p,c,target=fixture(78391+i,cat)
            cases={'MA_P_2hop':linear2(p)}
            for budget in ('sum1','family_count'):
                for gamma in (0,.65):
                    cases[f'{budget}/gamma={gamma}']=run(p,c,budget=budget,**dict(FROZEN,gamma=gamma))[0]
            if cat=='overlap':
                separate=[dict(x,family=j) for j,x in enumerate(c)]
                cases['sum1/ignore_family']=run(p,separate,**FROZEN)[0]
            for name,rank in cases.items():
                r=next((j+1 for j,(w,_) in enumerate(rank) if w in target),0)
                metrics[name].append(r)
        print(cat, 'n=40')
        for name,ranks in metrics.items():
            print(name,'R@5',sum(0<r<=5 for r in ranks)/40,'MRR',round(sum(1/r for r in ranks if r)/40,4),'Top1',ranks.count(1)/40)
if __name__=='__main__':main()
