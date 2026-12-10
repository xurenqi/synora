"""Fresh multi-session shadow integration diagnostic, no private data."""
import json,os,sqlite3,time
from unittest.mock import patch
from rebuild import ma_advisor,ma_unified
from rebuild.ma_runtime import relation_candidates as graph

DOCS=[
 ("p01","a","我喜欢柿饼"),("p02","b","柿饼属于果脯"),
 ("p03","a","我拥有望远镜"),("p04","b","望远镜属于光学仪器"),
 ("p05","b","南浦书店位于西桥街"),("p06","a","我爱去南浦书店"),
 ("p07","a","我买了羽毛球拍花了260元。"),
 ("p08","a","许安喜欢乌龙茶"),("p09","b","乌龙茶属于茶叶"),
 ("p10","a","阿宁喜欢风筝"),("p11","b","阿宁喜欢纸雕"),
 ("p12","a","风筝属于玩具"),("p13","b","纸雕属于手工艺"),
 ("p14","b","我不喜欢榴莲"),("p15","b","榴莲属于水果"),
 ("p16","b","假设我喜欢金桔"),("p17","b","小说里我拥有游艇"),
 ("p18","c","我喜欢芭乐"),("p19","c","芭乐属于水果"),
 ("p20","a","我上周去海边散步。"),("p21","a","我拥有露营炉"),
 ("p22","b","露营炉属于炊具"),("p23","a","周珂拥有电子琴"),
 ("p24","b","电子琴属于乐器"),("p25","b","我不喜欢柿饼"),
]
# Fixed gold is source relevance, not verified truth or final answer.
CASES=[
 ("我拥有的东西属于哪类？",["p03","p04","p21","p22"],[]),
 ("许安喜欢的饮品属于哪类？",["p08","p09"],[]),
 ("周珂拥有的物品属于哪类？",["p23","p24"],[]),
 ("南浦书店位于哪里？",["p05"],[]),
 ("我爱去的书店位于哪里？",["p06","p05"],[]),
 ("阿宁喜欢的东西属于哪类？",["p10","p11","p12","p13"],[]),
 ("我喜欢什么？",["p01","p25","p06","p14"],[]),
 ("我以前喜欢什么？",["p01","p25","p06","p14"],[]),
 ("我不喜欢什么水果？",["p14","p15"],[]),
 ("羽毛球拍花了多少钱？",["p07"],[]),
 ("羽毛球拍用什么方式付款？",[],[]),
 ("许安住在哪里？",[],[]),
 ("我拥有的游艇是什么型号？",[],[]),
 ("我喜欢的东西属于哪类？",["p01","p25","p06","p14"],["p25"]),
]
def run():
 db=sqlite3.connect(":memory:");db.row_factory=sqlite3.Row
 db.executescript("""
 CREATE TABLE rebuild_sessions(id TEXT PRIMARY KEY,owner TEXT);
 CREATE TABLE rebuild_session_options(session TEXT,deleted_at REAL);
 CREATE TABLE rebuild_turns(id TEXT PRIMARY KEY,session TEXT,prompt TEXT,
  answer TEXT,created REAL,event INTEGER,state TEXT);
 INSERT INTO rebuild_sessions VALUES('a','fixture'),('b','fixture'),('c','other');
 """)
 now=time.time()
 for i,(ref,s,body) in enumerate(DOCS):
  db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?)",
             (ref,s,body,"知道了。",now-1000+i,i,"done"))
 for owner in ("fixture","other"):
  graph.sync(db,owner,ma_advisor.history(db,owner,"",before=now))
 rows=[]
 original=graph.bundle
 for q,gold,visible in CASES:
  gold={x+":user" for x in gold if x not in visible}
  captured=[]
  def capture(*a,**kw):
   r=original(*a,**kw);captured.append(r);return r
  with patch.dict(os.environ,{"SYNORA_MA_EVIDENCE_MODE":"legacy"}):
   old=ma_unified.prepare(db,"fixture","req",q,now,visible,False)
   p0=ma_unified.propose(old,"fixture","req",q,{"route":"A"},now,visible)
  with patch.dict(os.environ,{"SYNORA_MA_EVIDENCE_MODE":"shadow"}):
   with patch.object(graph,"bundle",side_effect=capture):
    new=ma_unified.prepare(db,"fixture","req",q,now,visible,False)
   p1=ma_unified.propose(new,"fixture","req",q,{"route":"A"},now,visible)
  for k in ("owner","request","route","reason","candidates"):
   assert p0[k]==p1[k],(q,k)
  for k in ("sufficient","gate_accepted","review_required","conflict","semantic_context_eligible"):
   assert p0["diagnostics"].get(k)==p1["diagnostics"].get(k),(q,k)
  d=p1["diagnostics"]["relation_shadow"];assert not d.get("query_plan_verified")
  b=captured[0] if captured else {"evidence":[],"paths":[]}
  rel=[e["ref"] for e in b["evidence"]]
  assert len(rel)<=3 and all(x.split(":")[0] not in ("p18","p19",*visible) for x in rel)
  assert len(rel)==d.get("evidence_count",0)
  legacy=[c["ref"] for c in p0["candidates"]]
  mixed=list(dict.fromkeys(rel+legacy))[:3]
  rows.append(dict(q=q,gold=sorted(gold),legacy=legacy,graph=rel,mixed=mixed,state=d["state"],paths=b["paths"]))
 def metric(k):
  returned=sum(len(x[k]) for x in rows);total=sum(len(x["gold"]) for x in rows)
  hit=sum(len(set(x[k])&set(x["gold"])) for x in rows)
  return dict(returned=returned,gold=total,hit=hit,precision=hit/max(1,returned),recall=hit/max(1,total),
    no_gold_nonempty=sum(not x["gold"] and bool(x[k]) for x in rows),
    complete=sum(bool(x["gold"]) and set(x["gold"])<=set(x[k]) for x in rows))
 result=dict(cases=len(rows),legacy_unchanged=len(rows),metrics={k:metric(k) for k in ("legacy","graph","mixed")},rows=rows)
 print(json.dumps(result,ensure_ascii=False,indent=2))
 db.close()
if __name__=="__main__":run()
