"""Diagnostic of input scale on Antigravity M2 synthetic dialogue fixtures.

Run: PYTHONPATH=/path/to/synora_ma_sandbox python weight_probe.py
Archive SHA256: 5243c5216c9cdeddcf2e3e4c760953ab7d9fa07b1ab65fc11a459f75f5171ae6
No new parameters fitted; prior held-out cases already inspected, not a fresh test.
DF counts exact concept-to-memory membership in these fixtures, not production MA.
"""
import math
from collections import Counter
from benchmarks import make_suite6_realistic_dialogue
from heldout_benchmarks import make_test6_unseen_dialogue
from run_heldout_eval import FROZEN
from algorithms import run_m2_coupled
from run_experiments import evaluate_suite


def weight_seeds(graph, seeds, mode):
    df = Counter(w for m in graph.memory_nodes for w in graph.raw_adj[m]
                 if graph.node_types[w]=='concept')
    n = len(graph.memory_nodes)
    known = [(w, a) for w, a in seeds if w in graph.norm_adj_map and a > 0]
    if mode=='equal' or not known:
        return seeds
    if mode=='equal_sum1':
        total=sum(a for _,a in known)
        return [(w,a/total) for w,a in known]
    # Existing MA formula; no DF for a synonym-only node is not evidence of rarity.
    vals=sorted(math.log((n+1)/(d+.5)) for d in df.values())
    neutral=vals[len(vals)//2] if vals else 1.
    ws=[(w,a*(math.log((n+1)/(df[w]+.5)) if w in df else neutral)) for w,a in known]
    total=sum(a for _,a in ws)
    budget=1 if mode=='sum1' else sum(a for _,a in known)
    return [(w,a*budget/total) for w,a in ws]


def main():
    for name, factory in [('dev',make_suite6_realistic_dialogue),('prior-heldout diagnostic',make_test6_unseen_dialogue)]:
        g,cases=factory()
        runners={m:(lambda g,c,m=m:run_m2_coupled(g,weight_seeds(g,c.seeds,m),**FROZEN,target_nodes=c.target_nodes_filter)) for m in ('equal','equal_sum1','sum1','matched')}
        runners['sparse_matched']=lambda g,c:run_m2_coupled(g,weight_seeds(g,c.seeds,'matched'),**dict(FROZEN,gamma=0),target_nodes=c.target_nodes_filter)
        results=evaluate_suite(name,g,cases,runners)
        print(name)
        for cat,models in results.items():
            print(cat, [(m, round(v['recall@5'],4),round(v['mrr@10'],4),round(v['reject_rate'],4)) for m,v in models.items()])
        for c in cases:
            if 'adversarial' in c.category:
                print(c.case_id,[(m,sorted(f(g,c).scores,key=f(g,c).scores.get,reverse=True)[:5]) for m,f in runners.items()])

if __name__=='__main__': main()
