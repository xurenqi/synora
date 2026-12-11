"""Compare actual serving proposal lists with bounded, tentative supplements.
Uses original M2 from the local supplied sandbox; no user data or API calls.
"""
import json,sys
from collections import defaultdict
from directed_bridge import prepare, run
from evaluate_joint import FROZEN


def append_distinct(primary, additional, limit=2):
    seen=set(primary); out=[]
    for ref in additional:
        if ref not in seen:
            seen.add(ref); out.append(ref)
        if len(out)>=limit:break
    return list(primary)+out


def preserve_attenuation(graph,candidates):
    # Relative normalization must not cancel the recognizer's absolute penalty.
    # Reuse the existing family cap on the pre-penalty weights to set the scale.
    original=[{**c,'weight':c.get('raw_weight',c['weight'])} for c in candidates]
    base,_,_=prepare(graph,original,'raw')
    denom=sum(v for _,v in base)
    return ([{**c,'weight':c['weight']/denom} for c in candidates] if denom else candidates)


def evaluate(data):
    graph=data['expanded']; terms={r['ref']:r['terms'] for r in graph['candidates']}
    rows=[]
    for c in data['cases']:
        n=c['native']; primary=n['tagged']; vis=set(c['visible'])
        ranks={k:n[k] for k in ('original','projected_base','tagged','secondary')}
        ranks['tagged+secondary']=append_distinct(primary,n['secondary'])
        ranks['original+secondary']=append_distinct(n['original'],n['secondary'])
        adjusted=preserve_attenuation(graph,c['seeds'])
        seeds,families,_=prepare(graph,adjusted,'raw')
        sim={(a,b):v for a,b,v in c['similarities']}
        traces={}
        for name,gamma in [('sparse',0.),('M2',FROZEN['gamma'])]:
            scores,res,_=run(graph,adjusted,budget='raw',similarities=sim,**dict(FROZEN,gamma=gamma))
            order=[ref for ref,_ in scores if ref not in vis]
            def shared(ref):
                for term in terms[ref]:
                    total=defaultdict(float)
                    for (node,_),mass in zip(seeds,res.node_sources.get(term,())):
                        total[families[node]]+=mass
                    if sum(v>=FROZEN['theta'] for v in total.values())>=2:return True
                return False
            ranks['tagged+'+name]=append_distinct(primary,order)
            ranks['tagged+'+name+'_shared']=append_distinct(primary,[r for r in order if shared(r)])
            traces[name]=dict(edges=res.edge_traversals,events=res.resonance_events,initial_budget=sum(w for _,w in seeds),ms=res.elapsed_ms)
        rows.append(dict(id=c['id'],targets=c['targets'],ranks=ranks,trace=traces,gate_original=n['gate_original'],gate_tagged=n['gate_tagged']))
    metrics={}
    for name in rows[0]['ranks']:
        pos=[c for c in rows if c['targets']]; neg=[c for c in rows if not c['targets']]
        hit=lambda c:bool(set(c['targets'])&set(c['ranks'][name]))
        metrics[name]=dict(hits=sum(hit(c) for c in pos),deep_hits=sum(hit(c) for c in pos if c['id']<8),top1=sum(bool(set(c['targets'])&set(c['ranks'][name][:1])) for c in pos),positive=len(pos),negative=len(neg),negative_nonempty=sum(bool(c['ranks'][name]) for c in neg),negative_extra=sum(len(set(c['ranks'][name])-set(c['ranks']['tagged'])) for c in neg),new_hits=[c['id'] for c in pos if hit(c) and not(set(c['targets'])&set(c['ranks']['tagged']))])
    return dict(metrics=metrics,cases=rows)

if __name__=='__main__':
    print(json.dumps(evaluate(json.load(open(sys.argv[1],encoding='utf-8'))),ensure_ascii=False))
