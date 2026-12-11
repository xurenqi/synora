"""Synthetic-only first graph ablation, actual frozen BGE and MA.
No production state or private messages, no new model.
"""
import os,sys,json,subprocess
from pathlib import Path
from collections import defaultdict
import numpy as np
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'experiments/ma/coupling_bridge'))
from rebuild import ma_persistent, ma_unified
from rebuild.ma_runtime import lexical_adapter as la
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
from graph import augment,propagate,project
from cases import TEXTS,CASES

def main():
    os.environ['SYNORA_MA_TOKENIZER']='lexical'
    rows=[];parents={};day=20900
    for i,(session,text) in enumerate(TEXTS):
        ref=str(i)+':user';rows.append(dict(id=ref,text=text,parent=parents.get(session,''),day=day+i/24))
        parents[session]=ref
    snap=ma_persistent.invoke('sync',None,events=rows)['state']
    now=day+2
    m=la.model(rows)
    queries=[dict(q=q,cues=la.cues(m,q)) for _,q,_ in CASES]
    packet=json.loads(subprocess.check_output(['node',str(Path(__file__).with_name('export.mjs'))],input=json.dumps(dict(snapshot=snap,queries=queries,day=now),ensure_ascii=False),text=True,cwd=ROOT))
    enc=BGESmallZhEmbedder(os.environ['SYNORA_MA_MODEL_CACHE'])
    refs=[r['id'] for r in rows];vec=enc.encode([r['text'] for r in rows])
    base=packet['graph'];inc=augment(base,refs,vec,semantic=False);sem=augment(base,refs,vec)
    for graph in (base,inc,sem):
        totals=defaultdict(float)
        for e in graph['edges']:totals[e['source']]+=e['weight']
        assert max(totals.values(),default=0)<=.700001
    assert not inc['semantic_pairs'] and base['nodes']!=inc['nodes']
    result=[]
    for i,(kind,q,target) in enumerate(CASES):
        target={x+':user' for x in target}
        native=ma_unified.propose((rows,set(),{},{}),'synthetic','new',q,{'route':'B'},now*86400,[])
        primary=[c['ref'] for c in native['candidates']]
        scores=enc.encode([q],is_query=True)[0]@vec.T
        dense=[refs[j] for j in np.argsort(-scores)[:3]]
        seeds=[(s['node'],s['weight']) for s in packet['seeds'][i]]
        item=dict(id=i,kind=kind,targets=sorted(target),primary=primary,dense=dense)
        for name,g in [('base',base),('incidence',inc),('semantic',sem)]:
            mass,edges=propagate(g,seeds)
            rank=[r for r,s in project(g,mass) if s>0 and r not in primary][:2]
            item[name]=dict(extra=rank,edges=edges,hit=bool(target.intersection(primary+rank)),new_hit=bool(target.intersection(rank)) and not target.intersection(primary))
        result.append(item)
    print('SENTENCE_GRAPH',json.dumps(dict(rows=len(rows),nodes=[len(g['nodes']) for g in (base,inc,sem)],edges=[len(g['edges']) for g in (base,inc,sem)],semantic_pairs=sem['semantic_pairs'],results=result),ensure_ascii=False))
if __name__=='__main__':main()
