"""Export synthetic fixtures using actual label/MA/BM25 implementations.
No private history, model calls or original M2 source in CI.
"""
import json, subprocess, sys
from pathlib import Path
from datetime import timedelta
ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT),str(ROOT/'experiments/ma/concept_labels')]
from eval_labels import build,evidence,BASE,la
from eval_holdout import TEXTS
from labels import active_view,query_packet

# Previously seen label test cases are regression, not blind evidence.
CASES=[
 ('203.0.113.54',['5']),('203.0.54.113',['6']),
 ('固件版本3.6.9',['7']),('固件版本3.9.6',['8']),
 ('C++编写',['9']),('C#编写',['10']),
 ('2027-03-03油画课',['11']),('2027-03-04油画课',['20']),
 ('设备检查2027-03-04',['13']),('Orvexa日志分析',['15','16']),
 ('Copper   Prism Ledger校准表',['2']),('2027-03-04',['13','20']),
 ('203.0.113.99',[]),('固件版本3.8.8',[]),('2027-02-29',[]),('Lunar Iridium Wheel',[]),
]
def main(output):
 state,sources,cache,errors,_=build(TEXTS)
 assert not errors,errors
 ev=evidence(state); model=la.model(ev.rows); ref=BASE+timedelta(days=5);day=ref.timestamp()/86400
 active,states=active_view(state,sources,day)
 known={t['node'] for tags in active.values() for t in tags}
 cases=[]
 for i,(q,target) in enumerate(CASES):
  visible=[str(j) for j,(sess,_) in enumerate(TEXTS) if sess!='a'] if i==10 else []
  p=query_packet(q,ref,ev,cache,model,known)
  assert not p['errors'],p['errors']
  assert p['scale']=='raw' and p['family_scope']=='query'
  bm=ev.bm25.score_all(q)
  bm=sorted((k for k,v in bm.items() if v>0 and k not in visible),key=lambda k:(-bm[k],k))
  cases.append(dict(id=i,targets=target,visible=visible,cues=la.cues(model,q),seeds=[{k:x[k] for k in ('node','value','weight','family','mapped')} for x in p['seeds']],bm25=bm))
 payload=dict(snapshot=state,active=active,day=day,cases=cases)
 r=subprocess.run(['node',str(Path(__file__).with_suffix('.mjs'))],input=json.dumps(payload,ensure_ascii=False),capture_output=True,text=True,check=True)
 result=json.loads(r.stdout)
 for c in result['cases']:
  assert all(s['mapped']==(s['node'] in {n['node'] for n in result['expanded']['nodes']}) for s in c['seeds'])
 Path(output).write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
 print('SYNTHETIC_JOINT',len(cases),len(result['base']['nodes']),len(result['expanded']['nodes']),len(result['expanded']['edges']))
if __name__=='__main__':main(sys.argv[1])
