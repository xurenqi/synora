"""Export synthetic fixtures using actual label/MA/BM25 implementations.
No private history, model calls or original M2 source in CI.
"""
import json, subprocess, sys
from pathlib import Path
from datetime import timedelta
ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT),str(ROOT/'experiments/ma/concept_labels')]
from eval_labels import build,evidence,timestamp,la
from fresh_dialogue_cases import TEXTS, CASES, VISIBLE
from labels import active_view,query_packet

# Fixed new dialogue cases; no tuning on this suite.
def main(output):
 state,sources,cache,errors,_=build(TEXTS)
 assert not errors,errors
 ev=evidence(state); model=la.model(ev.rows); ref=timestamp(len(TEXTS)-1)+timedelta(days=1);day=ref.timestamp()/86400
 active,states=active_view(state,sources,day)
 known={t['node'] for tags in active.values() for t in tags}
 cases=[]
 for i,(q,target) in enumerate(CASES):
  visible=VISIBLE.get(i,[])
  p=query_packet(q,ref,ev,cache,model,known)
  assert not p['errors'],p['errors']
  assert p['scale']=='raw' and p['family_scope']=='query'
  bm=ev.bm25.score_all(q)
  bm=sorted((k for k,v in bm.items() if v>0 and k not in visible),key=lambda k:(-bm[k],k))
  cases.append(dict(id=i,targets=target,visible=visible,cues=la.cues(model,q),seeds=[{k:x[k] for k in ('node','value','weight','family','mapped')} for x in p['seeds']],bm25=bm))
 payload=dict(snapshot=state,active=active,day=day,cases=cases)
 r=subprocess.run(['node',str(Path(__file__).with_name('export_joint.mjs'))],input=json.dumps(payload,ensure_ascii=False),capture_output=True,text=True)
 if r.returncode:raise RuntimeError(r.stderr)
 result=json.loads(r.stdout)
 for c in result['cases']:
  assert all(s['mapped']==(s['node'] in {n['node'] for n in result['expanded']['nodes']}) for s in c['seeds'])
 Path(output).write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
 print('SYNTHETIC_JOINT',len(cases),len(result['base']['nodes']),len(result['expanded']['nodes']),len(result['expanded']['edges']))
if __name__=='__main__':main(sys.argv[1])
