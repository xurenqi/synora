"""Actual CPU BGE + serving ma_unified.propose/secondary_proposal, on synthetic data only.
Inject projected native MA signal packets only; all Python serving logic and weights unchanged.
"""
import json, os, subprocess, sys
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT),str(ROOT/'experiments/ma/concept_labels')]
from eval_labels import build,evidence,timestamp,la
from fresh_dialogue_cases import TEXTS,CASES,VISIBLE
from labels import active_view,query_packet
from rebuild import ma_unified
from rebuild.ma_runtime import encoder

def refs(proposal):
    return [c['ref'].removesuffix(':user') for c in proposal['candidates']]
def main(output):
    state,sources,cache,errors,_=build(TEXTS)
    assert not errors,errors
    ev=evidence(state); model=la.model(ev.rows); ref=timestamp(len(TEXTS)-1)+timedelta(days=1);day=ref.timestamp()/86400
    active,_=active_view(state,sources,day)
    known={t['node'] for tags in active.values() for t in tags}
    cases=[]
    for i,(q,targets) in enumerate(CASES):
        p=query_packet(q,ref,ev,cache,model,known)
        assert not p['errors'],p['errors']
        cases.append(dict(id=i,query=q,targets=targets,visible=VISIBLE.get(i,[]),cues=la.cues(model,q),seeds=[{k:x[k] for k in ('node','value','weight','family','mapped','raw_weight','fragment_factor') if k in x} for x in p['seeds']]))
    r=subprocess.run(['node',str(Path(__file__).with_name('native_packets.mjs'))],input=json.dumps(dict(snapshot=state,active=active,day=day,cases=cases),ensure_ascii=False),capture_output=True,text=True,check=True)
    result=json.loads(r.stdout)
    def rid(s):return s+':user' if s else ''
    rows=[{**r,'id':rid(r['id']),'parent':rid(r['parent'])} for r in state['rows']]
    snapshot=(rows,set(),{}, {})
    enc,_=ma_unified._models(ma_unified.configured()) # existing model + tokenizer hash checks
    for c in result['cases']:
        assert all(s['mapped']==(s['node'] in {n['node'] for n in result['expanded']['nodes']}) for s in c['seeds'])
        q=c.pop('query'); visible=c['visible']; request=str(c['id'])
        # Verify the unchanged serving path separately; projected packet uses the same MA equations.
        original=ma_unified.propose(snapshot,'synthetic',request,q,{'route':'B'},ref.timestamp(),visible)
        with patch.object(encoder,'call_ma_bridge',return_value=c.pop('raw_base')):
            projected_base=ma_unified.propose(snapshot,'synthetic',request,q,{'route':'B'},ref.timestamp(),visible)
        with patch.object(encoder,'call_ma_bridge',return_value=c.pop('raw_tagged')):
            tagged=ma_unified.propose(snapshot,'synthetic',request,q,{'route':'B'},ref.timestamp(),visible)
        # New production hook, with real unmodified native ranking, not the research projection.
        with patch.dict(os.environ,{"SYNORA_MA_STRUCTURED_LABELS":"review"}):
            reviewed=ma_unified.propose(snapshot,'synthetic',request,q,{'route':'B'},ref.timestamp(),visible)
        second=ma_unified.secondary_proposal(snapshot,'synthetic','new-query',q,ref.timestamp(),visible)
        c['native']=dict(reviewed=refs(reviewed),review_state=reviewed['diagnostics'].get('structured_label_state'),review_intent=reviewed['diagnostics'].get('intent'),review_gate=reviewed['diagnostics'].get('gate_accepted',False),original=refs(original),projected_base=refs(projected_base),tagged=refs(tagged),secondary=refs(second),gate_original=original['diagnostics'].get('gate_accepted',False),gate_tagged=tagged['diagnostics'].get('gate_accepted',False),semantic_original=original['diagnostics'].get('semantic_context_eligible',False),semantic_tagged=tagged['diagnostics'].get('semantic_context_eligible',False))
        # Real BGE pairwise cosine; never embed synthetic typed node syntax.
        known_seeds={s['node']:s['value'] for s in c['seeds'] if s['mapped']}
        ids=list(known_seeds)
        v=enc.encode([known_seeds[k] for k in ids])
        sim=v@v.T
        c['similarities']=[[a,b,float(max(-1.,min(1.,sim[i,j])))] for i,a in enumerate(ids) for j,b in enumerate(ids) if i<j]
    Path(output).write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
    print('NATIVE_BGE',json.dumps(dict(cases=len(cases),nodes=[len(result['base']['nodes']),len(result['expanded']['nodes'])],base_projection_agreement=sum(c['native']['original']==c['native']['projected_base'] for c in result['cases']),encoded=enc.total_encoded,results=[dict(id=c['id'],targets=c['targets'],native=c['native']) for c in result['cases']]),ensure_ascii=False))
if __name__=='__main__':main(sys.argv[1])
