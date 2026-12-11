"""Fixed new dialogue benchmark: compare supplemental retrieval, not answers.
Preserve primary top five, allow two additional distinct source refs.
Use the frozen M2 parameters and exactly the same seeds for gamma=0.
No gold labels used in candidate selection; no BGE model in this diagnostic.
"""
import json,sys
from evaluate_joint import FROZEN,rrf
from directed_bridge import run,prepare
from collections import defaultdict


def evaluate(data):
    rows=[]
    graph=data['expanded']
    terms={r['ref']:r['terms'] for r in graph['candidates']}
    for c in data['cases']:
        visible=set(c['visible'])
        primary=rrf(c['expanded']['B'],c['expanded']['P'],c['bm25'])
        base=rrf(c['old']['B'],c['old']['P'],c['bm25'])
        ranks={'original5':base[:5],'primary5':primary[:5],'primary7':primary[:7]}
        seeds,families,_=prepare(graph,c['seeds'])
        # Evidence of multiple families reaching a shared term, not an assertion
        # of factual correctness. Threshold uses the frozen per-step theta.
        traces={}
        for name,gamma in [('sparse',0.),('M2',FROZEN['gamma'])]:
            scored,res,unknown=run(graph,c['seeds'],**dict(FROZEN,gamma=gamma))
            order=[ref for ref,_ in scored if ref not in visible]
            novel=[ref for ref in order if ref not in primary[:5]]
            def shared(ref):
                for w in terms[ref]:
                    totals=defaultdict(float)
                    for (node,_),mass in zip(seeds,res.node_sources.get(w,())):
                        totals[families[node]]+=mass
                    if sum(v>=FROZEN['theta'] for v in totals.values())>=2:return True
                return False
            qualified=[ref for ref in novel if shared(ref)]
            ranks[name+'5']=order[:5]
            ranks['primary+'+name]=primary[:5]+novel[:2]
            ranks['primary+'+name+'_shared']=primary[:5]+qualified[:2]
            traces[name]={'unknown':len(unknown),'events':res.resonance_events,'edges':res.edge_traversals,'supplement':novel[:2],'shared_supplement':qualified[:2]}
        rows.append(dict(id=c['id'],targets=c['targets'],ranks=ranks,traces=traces))
    metrics={}
    for name in rows[0]['ranks']:
        pos=[c for c in rows if c['targets']]; neg=[c for c in rows if not c['targets']]
        hits=lambda c:bool(set(c['targets'])&set(c['ranks'][name]))
        metrics[name]=dict(hits=sum(hits(c) for c in pos),positive=len(pos),deep_hits=sum(hits(c) for c in pos if c['id']<8),deep_positive=sum(c['id']<8 for c in pos),top1=sum(bool(set(c['targets'])&set(c['ranks'][name][:1])) for c in pos),negative_nonempty=sum(bool(c['ranks'][name]) for c in neg),negative=len(neg),negative_extra=sum(len(set(c['ranks'][name])-set(c['ranks']['primary5'])) for c in neg),new_hits=[c['id'] for c in pos if hits(c) and not (set(c['targets'])&set(c['ranks']['primary5']))])
    return dict(metrics=metrics,cases=rows)
if __name__=='__main__':
    print(json.dumps(evaluate(json.load(open(sys.argv[1],encoding='utf-8'))),ensure_ascii=False))
