"""New synthetic multi-session release probe: actual local BGE and B review."""
import json,os,sqlite3,time
from unittest.mock import patch
from rebuild import ma_advisor,ma_unified
from rebuild.ma_runtime import relation_candidates as graph

DOCS=[
 ("s01","a","我喜欢杨梅"),("s02","b","杨梅属于水果"),
 ("s03","a","我拥有小提琴"),("s04","b","小提琴属于乐器"),
 ("s05","a","我买保温杯花了86元。"),("s06","b","我的保温杯是蓝色。"),
 ("s07","a","我买滑板用现金付款。"),("s08","b","滑板型号是SK20。"),
 ("s09","a","赵可喜欢红茶"),("s10","b","赵可喜欢蜜桃"),
 ("s11","a","红茶属于茶饮"),("s12","b","蜜桃属于水果"),
 ("s13","a","我爱去白鹿茶馆"),("s14","b","白鹿茶馆位于青石路"),
 ("s15","b","我不喜欢杨梅"),("s16","a","我喜欢米糕"),
 ("s17","b","米糕属于糕点"),("s18","a","假设我拥有跑车"),
 ("s19","c","我买保温杯花了900元。"),("s20","c","我拥有风琴"),
 ("s21","a","我周末修好了窗帘。"),("s22","b","我买耳机花了219元。")]
CASES=[
 ("我拥有的物品属于哪类？",["s03","s04"],[]),
 ("我爱去的地方位于哪里？",["s13","s14"],[]),
 ("我喜欢的东西属于哪类？",["s01","s02","s15","s16","s17"],[]),
 ("赵可喜欢的东西属于哪类？",["s09","s10","s11","s12"],[]),
 ("我的保温杯花了多少钱？",["s05"],[]),
 ("我的保温杯是什么颜色？",["s06"],[]),
 ("我的保温杯用什么方式付款？",[],[]),
 ("滑板型号是什么？",["s08"],[]),
 ("滑板用什么方式付款？",["s07"],[]),
 ("我的耳机是什么品牌？",[],[]),
 ("我拥有的跑车是什么型号？",[],[]),
 ("我以前喜欢什么？",["s01","s15","s16"],[]),
 ("我爱去的地方位于哪里？",["s13"],["s14"]),
 ("我拥有的物品属于哪类？",[],["s03","s04"]),
]
def main():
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
 for q,gold,visible in CASES:
  gold={v+":user" for v in gold}
  def run(mode):
   with patch.dict(os.environ,{"SYNORA_MA_EVIDENCE_MODE":mode}):
    snapshot=ma_unified.prepare(db,"fixture","req",q,now,visible,False)
    p=ma_unified.propose(snapshot,"fixture","req",q,{"route":"A"},now,visible)
    secondary=ma_unified.secondary_proposal(snapshot,"fixture","req",q,now,visible)
    return p,secondary
  p0,b0=run("legacy");p1,b1=run("review")
  for key in ("owner","request","route","reason","candidates"):
   assert p0[key]==p1[key],(q,key)
  for key in ("sufficient","gate_accepted","review_required","conflict","semantic_context_eligible"):
   assert p0["diagnostics"].get(key)==p1["diagnostics"].get(key),(q,key)
  assert "_refs" not in p1["diagnostics"].get("relation_shadow",{})
  assert p1["diagnostics"]["combined_evidence_shadow"]["state"]!="unavailable",q
  d=b1["diagnostics"].get("combined_evidence",{})
  assert d.get("state")!="unavailable",q
  x=[c["ref"] for c in b0["candidates"]];y=[c["ref"] for c in b1["candidates"]]
  assert len(y)<=3 and all(c["confidence"]=="tentative" and c["role"]=="user" for c in b1["candidates"])
  assert all(v.split(":")[0] not in ("s19","s20",*visible) for v in y)
  for c in b1["candidates"]:
   assert c["digest"]==ma_advisor._digest(ma_advisor._source(db,"fixture",c["turn"],"user"))
  if d.get("state") in ("protected_evidence","legacy"):assert x==y,q
  rows.append(dict(q=q,gold=sorted(gold),legacy=x,review=y,decision=d.get("state","no_pool"),
                   graph=p1["diagnostics"]["relation_shadow"]["state"]))
 def metrics(k):
  n=sum(len(r[k]) for r in rows);g=sum(len(r["gold"]) for r in rows)
  h=sum(len(set(r[k])&set(r["gold"])) for r in rows)
  return dict(returned=n,gold=g,hit=h,precision=h/max(n,1),recall=h/max(g,1),
              no_gold_nonempty=sum(not r["gold"] and bool(r[k]) for r in rows))
 print(json.dumps(dict(cases=len(rows),primary_unchanged=len(rows),metrics={k:metrics(k) for k in ("legacy","review")},rows=rows),ensure_ascii=False,indent=2))
 db.close()
if __name__=="__main__":main()
