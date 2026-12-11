"""Evaluate exported native graphs locally against the supplied original M2.
PYTHONPATH=/path/to/original/sandbox python evaluate_joint.py synthetic_joint.json
Only a regression on already seen synthetic label queries; not production fusion.
"""
import json,sys,statistics
from collections import defaultdict
from directed_bridge import run
FROZEN=dict(delta=.5,eta=.38,gamma=.65,beta=.03,theta=.0015,t_max=12,tau_syn=.78)

def rrf(*ranks):
    scores=defaultdict(float)
    for rank in ranks:
        for i,k in enumerate(rank[:10]):scores[k]+=1/(60+i+1)
    return sorted(scores,key=lambda k:(-scores[k],k))

def evaluate(data):
    base,expanded=data['base'],data['expanded']
    # Preserve original effective edges while keeping the added exact label terms.
    no_links=dict(expanded,edges=base['edges'])
    result=[]
    for c in data['cases']:
        visible=set(c['visible']); seeds=c['seeds']
        old=rrf(c['old']['B'],c['old']['P'],c['bm25'])
        tagged=rrf(c['expanded']['B'],c['expanded']['P'],c['bm25'])
        ranks={'old':old,'tagged':tagged}
        trace={}
        for name,graph,gamma in [('sparse',expanded,0),('coupled',expanded,.65),('no_links',no_links,.65)]:
            scored,res,unknown=run(graph,seeds,**dict(FROZEN,gamma=gamma))
            rank=[k for k,v in scored if k not in visible]
            ranks[name]=rank
            ranks['tagged+'+name]=rrf(c['expanded']['B'],c['expanded']['P'],c['bm25'],rank)
            trace[name]=dict(events=res.resonance_events,edges=res.edge_traversals,peak=res.peak_total_energy,ms=res.elapsed_ms,unknown=len(unknown))
        result.append(dict(id=c['id'],targets=c['targets'],ranks=ranks,trace=trace))
    metrics={}
    for name in result[0]['ranks']:
        pos=[c for c in result if c['targets']];neg=[c for c in result if not c['targets']]
        rr=[next((i+1 for i,k in enumerate(c['ranks'][name][:10]) if k in c['targets']),0) for c in pos]
        metrics[name]=dict(top1=rr.count(1),r5=sum(0<r<=5 for r in rr),mrr10=sum(1/r for r in rr if r)/len(rr),positive=len(pos),negative_nonempty=sum(bool(c['ranks'][name]) for c in neg),negative=len(neg))
    return dict(metrics=metrics,cases=result)
if __name__=='__main__':print(json.dumps(evaluate(json.load(open(sys.argv[1],encoding='utf-8'))),ensure_ascii=False))
