"""Fresh chronological synthetic evaluation of the native MA type learner.

Actual SQLite, Chat, BGE, MA and M2. DS labels and Qwen choices are scripted;
explicit ratings are synthetic ground truth, not real users. No paid calls.
The holdout questions are never sent or labelled before prediction.
"""
import json,os,time,tempfile,statistics
from pathlib import Path
from unittest.mock import patch
from rebuild import ace,ma_settings,ma_unified,ma_learning,dialogue_type_learning as dl
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import tid
from rebuild.test_dialogue_types import tagged
from synora.runtime import Reply

# Each episode: target (type), related alternative (type), related question
# (type). Alternative is not automatically false: only target is rated +1.
# Two learning examples per function, then new topics and phrasings.
TRAIN=[
("决策","提问","木工台最后选了榉木面板。","木工台也有人建议使用松木面板。","木工台应该用哪种面板？","之前木工台最后决定用什么面板？"),
("决策","提问","窗帘最终确定用浅灰遮光布。","窗帘也考虑过米色半透布。","窗帘颜色要怎么选？","之前窗帘最后决定用什么材质？"),
("偏好","提问","我更喜欢带酸味的青苹果。","红苹果价格比较便宜。","苹果是买红色还是绿色？","我之前说喜欢吃什么苹果？"),
("偏好","提问","我喜欢听只有钢琴的背景音乐。","吉他背景音乐也可以试试。","背景音乐用钢琴还是吉他？","我之前说喜欢听什么背景音乐？"),
("解释","提问","风扇噪声是因为防护罩螺钉松动。","风扇噪声也可能来自轴承。","风扇噪声为什么变大？","之前风扇产生噪声的原因是什么？"),
("解释","提问","窗户结露是因为室内湿气遇冷凝结。","窗户结露也可能与通风不足有关。","窗户为什么有水珠？","之前窗户结露的原因是什么？"),
("计划","提问","自行车保养安排在下周二傍晚。","自行车保养也可以提前到周末。","自行车什么时候去保养？","之前自行车计划什么时候保养？"),
("计划","提问","陶艺课准备安排在下周五下午。","陶艺课周六也有空位。","陶艺课什么时候去上？","之前陶艺课计划什么时候上？"),
]
HOLDOUT=[
("决策","提问","花盆底座最后决定使用软木垫。","花盆底座有人推荐橡胶垫。","花盆底座到底选哪种？","咱们最后定下的花盆底座是啥？"),
("决策","提问","台灯最终选定旋钮调光。","台灯也讨论过触摸调光。","台灯调光选哪个方案？","之前台灯最后决定用什么调光方式？"),
("决策","提问","露营装备决定保留双人帐篷。","露营装备也考虑过单人帐篷。","露营要带哪顶帐篷？","还记得帐篷的最终选择吗？"),
("偏好","提问","我偏爱不加糖的桂花酸梅汤。","桂花酸梅汤加糖会更甜。","酸梅汤加不加糖？","我之前说喜欢喝什么酸梅汤？"),
("偏好","提问","我喜欢纸质手账的点阵内页。","纸质手账还有横线内页。","手账用横线还是点阵？","手账内页我平时中意哪种？"),
("偏好","提问","我最喜欢雨天时听轻柔的爵士乐。","雨天也有人听白噪声。","雨天听什么比较好？","我雨天爱听啥来着？"),
("解释","提问","打印纸卡住是因为进纸滚轮上粘了纸屑。","打印机卡纸也可能是纸张潮湿。","打印机为何总卡纸？","之前打印机卡纸的原因是什么？"),
("解释","提问","茶壶出水变慢是因为滤网被茶叶堵住。","茶壶出水慢也可能是壶嘴太窄。","茶壶怎么倒水这么慢？","那次茶壶倒水不顺究竟是怎么回事？"),
("解释","提问","投影画面偏黄是因为色温设置过低。","投影偏黄也可能是幕布发黄。","投影颜色怎么不对？","上次投影泛黄为何发生？"),
("计划","提问","旧收音机准备在周三晚上修理。","旧收音机周日也能送去修。","收音机哪天修？","之前收音机计划什么时候修理？"),
("计划","提问","阳台植物换盆安排在周六清晨。","植物换盆可以选阴天。","阳台植物什么时候换盆？","换盆这件事咱们约在哪个时段？"),
("计划","提问","羊毛围巾打算月底寄给朋友。","羊毛围巾也可以当面送。","围巾什么时候寄？","围巾寄出日程当时怎么排的？"),
]
NEG=[
("之前相机镜头最后决定用什么焦段？",["回忆","提问"]),
("还记得我最喜欢哪个出版社吗？",["回忆","提问"]),
("冰箱当时为什么发出异响？",["回忆","提问"]),
("我们计划什么时候去看海？",["回忆","提问"]),
]
class Model:
 def __init__(self,name):
  self.name=name;self.model="scripted-fixture";self.requests=[];self.fn=lambda m:"收到。"
 async def complete(self,messages):
  self.requests.append(messages)
  return Reply(self.fn(messages),{})
def usertags(case):
 # Query is a recall request, plus dialogue function; source tags differ.
 return ["回忆","提问"]
def seed(chat,owner,ds,cases):
 records=[]
 for kind,_,target,alternative,question,query in cases:
  sid=chat.create(owner);refs=[]
  for body,labels in [(target,[kind]),(alternative,["建议","推测"]),(question,["提问"])]:
   turn=tid();ds.fn=lambda m,labels=labels:tagged("知道了。",labels,["确认"])
   assert chat.send(owner,sid,turn,ds.name,body)["state"]=="done"
   refs.append(turn+":user")
  records.append(dict(query=query,target=refs[0],refs=refs,truth=usertags((kind,)),body=target))
 return records
def metrics(records):
 pos=[r for r in records if r["target"]]
 neg=[r for r in records if not r["target"]]
 out={"queries":len(records),"positive":len(pos),"prediction_coverage":sum(bool(r["dist"]) for r in records),
      "top_type_hit":sum(bool(r["dist"]) and max(r["dist"],key=r["dist"].get) in r["truth"] for r in records),
      "median_prepare_ms":statistics.median(r["prepare_ms"] for r in records),"methods":{}}
 for key in ("base","weak","learned"):
  hit=lambda r:r["target"] in r[key]
  out["methods"][key]=dict(recall=sum(hit(r) for r in pos),
       gained=sum(hit(r) and not r["target"] in r["base"] for r in pos),
       lost=sum(not hit(r) and r["target"] in r["base"] for r in pos),
       changed=sum(r[key]!=r["base"] for r in records),
       no_answer_candidates=sum(len(r[key]) for r in neg))
 return out
def main():
 os.environ.update(SYNORA_MA_TOKENIZER="lexical",SYNORA_MA_M2_MODE="review",
                   SYNORA_DIALOGUE_TYPES="collect",SYNORA_DIALOGUE_TYPE_LEARNING="shadow")
 from rebuild.ma_runtime.lexical_adapter import prior
 prior()
 with tempfile.TemporaryDirectory() as root:
  ds=Model("DeepSeek");q=Model("Qwen")
  chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=False,ma_available=True)
  owner="synthetic-types";ace.save_settings(chat.store,owner,"manual","A",False)
  training=seed(chat,owner,ds,TRAIN)
  ma_settings.save(chat,owner,{"mode":"consume","archive":False})
  ace.save_settings(chat.store,owner,"manual","B",False)
  train_results=[]
  for case in training:
   offered=[]
   def select(messages):
    obj=json.loads(messages[-1]["content"])
    candidates=obj.get("known_context",{}).get("ma_candidates",[])
    # Preflight wire may use ma:1 etc. The fixture may select only the
    # actual offered verbatim source, and must echo its offered alias.
    offered.extend({"source":c["source"],"role":c["role"],"quote":c["quote"]} for c in candidates)
    pick=next((c for c in candidates if c.get("role")=="user" and c.get("quote")==case["body"]),None)
    return json.dumps({"context":"","need":"","evidence":[{"source":pick["source"],"quote":pick["quote"]}] if pick else []},ensure_ascii=False)
   def answer(messages):
    text="\n".join(m["content"] for m in messages)
    return tagged("已找到当时的记录。" if case["body"] in text else "目前不能确认。",case["truth"],["解答"])
   q.fn=select;ds.fn=answer
   sid=chat.create(owner);turn=tid();n=len(ds.requests);k=len(q.requests)
   result=chat.send(owner,sid,turn,ds.name,case["query"])
   assert result["state"]=="done"
   assert (len(ds.requests)-n,len(q.requests)-k)==(1,1)
   with chat.store.transaction() as db:
    row=db.execute("SELECT * FROM rebuild_dialogue_type_feedback WHERE turn=?",(turn,)).fetchone()
    assert row is not None,"no feedback receipt"
    receipt=json.loads(row["offers"])
    assert any(json.loads(r[0]).get("turn")==turn for r in db.execute(
         "SELECT payload FROM events WHERE actor=? AND topic='rebuild.ma.shadow'",(owner,))),"native MA skipped"
    hit=any(o["ref"]==case["target"] for o in receipt)
    visible=any(c["role"]=="user" and c["quote"]==case["body"] for c in offered)
    projected=any(o["projected"] and o["ref"]==case["target"] for o in receipt)
    assert not visible or hit, "offered exact target not in canonical receipt"
    assert not projected or visible, "unexpected projection receipt"
    assert not visible or projected, ("valid offered alias was not projected", offered, row["state"])
    if hit:
     ma_learning.rate(db,owner,turn,case["target"],1)
    train_results.append(dict(query=case["query"],hit=hit,state=row["state"],offers=len(receipt),
          visible=visible,projected=projected,wire=offered))
   print("TYPE_TRAIN",json.dumps(train_results[-1],ensure_ascii=False),flush=True)
  assert any(r["projected"] for r in train_results), "no valid positive training projection; cannot evaluate learning"
  # New source topics enter after training. No holdout query/label exists yet.
  ma_settings.save(chat,owner,{"mode":"off","archive":False})
  ace.save_settings(chat.store,owner,"manual","A",False)
  held=seed(chat,owner,ds,HOLDOUT)
  held.extend(dict(query=x,target=None,refs=[],truth=t) for x,t in NEG)
  records=[]
  for case in held:
   request=tid();query=case["query"];before=time.time()
   with chat.store.transaction(write=False) as db:
    snapshot=ma_unified.prepare(db,owner,request,query,before,[],False)
    started=time.perf_counter()
    full=dl.prepare(db,owner,query,snapshot[0],request,before=before,policy_mode="review")
    prep=(time.perf_counter()-started)*1000
    with patch.object(dl,"reward",return_value=0.):
     weak=dl.prepare(db,owner,query,snapshot[0],request,before=before,policy_mode="review")
   # Baseline and both variants share exact native snapshot & original feedback.
   args=(snapshot,owner,request,query,{"route":"B"},before,[])
   proposals=[ma_unified.propose(*args),ma_unified.propose(*args,type_policy=weak),
              ma_unified.propose(*args,type_policy=full)]
   def refs(p):return [r["ref"] for r in p["candidates"]]
   base=proposals[0]
   for p in proposals:
    assert p["diagnostics"].get("m2",{}).get("state")!="unavailable"
    assert p["candidates"][:1]==base["candidates"][:1],"primary changed"
    assert p["diagnostics"].get("gate_accepted")==base["diagnostics"].get("gate_accepted")
   item=dict(query=query,target=case["target"],truth=case["truth"],dist=full["query_types"],
       observations=full["observations"],pairs=full["learned_pairs"],prepare_ms=prep,
       base=refs(base),weak=refs(proposals[1]),learned=refs(proposals[2]),
       eligible=bool(proposals[2]["diagnostics"].get("dialogue_type_learning",{}).get("alternate")))
   records.append(item);print("TYPE_CASE",json.dumps(item,ensure_ascii=False),flush=True)
  summary=metrics(records);summary["training"]=dict(queries=len(train_results),
    hits=sum(r["hit"] for r in train_results),projected=sum(r["projected"] for r in train_results),
    receipts=len(train_results))
  print("TYPE_METRICS",json.dumps(summary,ensure_ascii=False),flush=True)
  Path("dialogue-type-native.json").write_text(json.dumps(dict(summary=summary,training=train_results,records=records),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
