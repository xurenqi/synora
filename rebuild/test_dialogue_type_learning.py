import json,os,tempfile,time,unittest
from unittest.mock import patch
from rebuild import dialogue_type_learning as dl,dialogue_types as dt,ma_learning,ace,ma_advisor,ma_unified
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import Recorder,tid
from rebuild.test_dialogue_types import tagged

class TypeLearningTests(unittest.TestCase):
 def test_unknown_and_bounded(self):
  self.assertEqual(dl.predict("火车", [("喜欢橘子",["偏好"])]),{})
  dist=dl.predict("我之前选了什么", [("我之前选了什么",["回忆","提问"])])
  self.assertAlmostEqual(sum(dist.values()),1)
  m=dl.accumulate([(["回忆"],["决策"],1,True)]*100+
                  [(["回忆"],["推测"],-1,False)]*100+
                  [(["回忆"],["闲聊"],0,False)]*100)
  self.assertGreater(dl.bonus({"回忆":1},["决策"],m),0)
  self.assertLess(dl.bonus({"回忆":1},["推测"],m),0)
  self.assertEqual(dl.bonus({"回忆":1},["闲聊"],m),0)
  self.assertLessEqual(abs(dl.bonus({"回忆":1},["决策"],m)),dl.LIMIT)
  self.assertEqual(dl.bonus({"回忆":1},["未标注"],m),0)
  self.assertLess(dl.bonus({"回忆":1},["决策"],dl.accumulate([(["回忆"],["决策"],0,True)]*100)),.02)
 def test_every_completed_turn_and_real_ratings(self):
  with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_DIALOGUE_TYPES":"collect","SYNORA_DIALOGUE_TYPE_LEARNING":"shadow"}):
   ds=Recorder("DeepSeek",[tagged("好。",("决策",),("确认",)),
       tagged("答复。",("回忆","提问"),("解答",)),"普通回复"],[])
   chat=Chat(root,[ds],independent_environment=True)
   owner="u";sid=chat.create(owner)
   ace.save_settings(chat.store,owner,"manual","A",False)
   src,q,missing=tid(),tid(),tid()
   chat.send(owner,sid,src,ds.name,"我们决定使用蓝色")
   query="我们之前决定什么？"
   chat.send(owner,sid,q,ds.name,query)
   chat.send(owner,sid,missing,ds.name,"新问题")
   with chat.store.transaction() as db:
    states={r["turn"]:r["state"] for r in db.execute("SELECT turn,state FROM rebuild_dialogue_type_feedback")}
    self.assertEqual(states,{src:"no_candidate",q:"no_candidate",missing:"untagged"})
    ref=src+":user";body=ma_advisor._source(db,owner,src,"user")
    ma_learning.remember_offers(db,owner,q,query,{"candidates":[dict(turn=src,role="user",ref=ref,digest=ma_advisor._digest(body))]})
    # Simulate actual validated projection receipt from MA, not model assertion.
    event=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(q,)).fetchone()[0]
    chat.store._event(db,"rebuild.ma.direct_projection",{"chat_event":event,"ref":ref,"digest":ma_advisor._digest(body)},owner)
    db.execute("DELETE FROM rebuild_dialogue_type_feedback WHERE turn=?",(q,))
    dl.capture(db,owner,q,event)
    receipt=json.loads(db.execute("SELECT offers FROM rebuild_dialogue_type_feedback WHERE turn=?",(q,)).fetchone()[0])
    self.assertTrue(receipt[0]["projected"]);self.assertFalse(receipt[0]["qwen_selected"])
    self.assertEqual(dl.prepare(db,owner,query,[{"id":ref}],"future",before=time.time()+1,policy_mode="shadow")["bonuses"][ref],0)
    chat.store._event(db,"rebuild.ma.selection",{"chat_event":event,"status":"projected","selector":"qwen","ref":ref,"digest":ma_advisor._digest(body)},owner)
    db.execute("DELETE FROM rebuild_dialogue_type_feedback WHERE turn=?",(q,))
    dl.capture(db,owner,q,event)
    dl.capture(db,owner,q,event)
    self.assertEqual(db.execute("SELECT count(*) FROM rebuild_dialogue_type_feedback WHERE turn=?",(q,)).fetchone()[0],1)
    self.assertEqual(db.execute("SELECT state FROM rebuild_dialogue_type_feedback WHERE turn=?",(q,)).fetchone()[0],"projected")
    rows=[{"id":ref}]
    def score(who=owner):
     return dl.prepare(db,who,query,rows,"future",before=time.time()+1,policy_mode="shadow")
    receipt=json.loads(db.execute("SELECT offers FROM rebuild_dialogue_type_feedback WHERE turn=?",(q,)).fetchone()[0])
    self.assertTrue(receipt[0]["qwen_selected"])
    weak=score()["bonuses"][ref]
    self.assertGreater(weak,0);self.assertLess(weak,.02)
    graph=dl.graph_view(db,owner)
    edge=next(e for e in graph["edges"] if e["source"]=="type:回忆" and e["target"]=="type:决策")
    self.assertGreater(edge["qwen_mass"],0)
    self.assertAlmostEqual(edge["signed_bonus"],dl.bonus({"回忆":1},["决策"],dl.accumulate([(["回忆","提问"],["决策"],0,True)])))
    self.assertNotIn(ref,json.dumps(graph));self.assertNotIn(query,json.dumps(graph))
    current=dl.graph_view(db,owner,request=q)
    self.assertEqual(current["edges"],[])
    self.assertTrue(any(n["label"]=="回忆" and n["current_user"] for n in current["nodes"]))
    self.assertEqual(dl.graph_view(db,"other")["nodes"],[])
    with self.assertRaises(KeyError):dl.graph_view(db,"other",request=q)
    ma_learning.rate(db,owner,q,ref,1)
    self.assertGreater(score()["bonuses"][ref],weak)
    ma_learning.rate(db,owner,q,ref,-1)
    self.assertLess(score()["bonuses"][ref],0)
    self.assertTrue(any(e["signed_bonus"]<0 for e in dl.graph_view(db,owner)["edges"]))
    ma_learning.rate(db,owner,q,ref,0)
    self.assertAlmostEqual(score()["bonuses"][ref],weak)
    self.assertEqual(score("other")["query_types"],{})
   chat.update_session(owner,sid,"delete",True)
   with chat.store.transaction(write=False) as db:
    self.assertEqual(dl.prepare(db,owner,query,rows,"future",before=time.time()+1,policy_mode="shadow")["query_types"],{})
    self.assertEqual(dl.graph_view(db,owner)["nodes"],[])
    with self.assertRaises(KeyError):dl.graph_view(db,owner,request=q)
   self.assertEqual(len(ds.requests),3)
 def test_scoped_type_graph_and_lexical_overlay(self):
  from rebuild.chat import make_app
  with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_DIALOGUE_TYPES":"collect","SYNORA_DIALOGUE_TYPE_LEARNING":"shadow"}):
   ds=Recorder("DeepSeek",[tagged("好。",("偏好",),("确认",)),tagged("好。",("计划",),("确认",))],[])
   chat=Chat(root,[ds],independent_environment=True)
   a=chat.create("u");b=chat.create("v");q=tid();other=tid()
   chat.send("u",a,q,"DeepSeek","我喜欢橘子")
   chat.send("v",b,other,"DeepSeek","我要旅行")
   app=make_app(chat,lambda _:None,"https://example.test",verified_principal=lambda _:("u",False))
   def get(query):
    status=[]
    body=b"".join(app({"PATH_INFO":"/api/star-map","REQUEST_METHOD":"GET","QUERY_STRING":query},lambda s,h:status.append(s)))
    return status[0],json.loads(body)
   with patch("rebuild.ma_concept_map.concepts",side_effect=lambda text:("橘子",) if "橘子" in text else ()):
    status,graph=get("mode=dialogue_type&scope=current&session="+a+"&turn="+q+"&window=turn")
    self.assertTrue(status.startswith("200"),status)
    self.assertEqual(graph["mode"],"dialogue_type")
    self.assertEqual(graph["activation_status"],"not_recorded")
    self.assertTrue(any(e["kind"]=="type_word_observation" and e["source"]=="type:偏好" for e in graph["edges"]))
    self.assertFalse(any(n["label"]=="计划" for n in graph["nodes"]))
    self.assertTrue(get("mode=dialogue_type&scope=current&session="+b)[0].startswith("403"))
    self.assertTrue(get("mode=dialogue_type&scope=current&session="+a+"&turn="+other+"&window=turn")[0].startswith("403"))
    status,graph=get("mode=dialogue_type&scope=current&session="+a)
    self.assertTrue(status.startswith("200"))
    self.assertEqual(graph["scope"],"current")
    self.assertNotIn("我喜欢橘子",json.dumps(graph,ensure_ascii=False))
   self.assertEqual(len(ds.requests),2)
 def test_auxiliary_selection_and_primary_protected(self):
  import numpy as np
  def row(ref):
   return {"id":ref,"text":ref,"bge_dense":.6,"bge_qa_ctx":.6,"joint_score":1.,
       "cand_is_question":False,"is_ack":False,"subj_mismatch":False,"slot_miss":False,"scalar_unmet":False}
  p,a,b,c=[row(s+":user") for s in ("p","a","b","c")]
  ranked=[p,a,b,c];v={x["id"]:np.eye(4)[i] for i,x in enumerate(ranked)}
  old=ma_unified.diverse_leads(ranked,v,p)
  new=ma_unified.diverse_leads(ranked,v,p,type_bonuses={"a:user":.1,"c:user":-.1,"p:user":-.1})
  self.assertEqual(old[0],new[0]);self.assertEqual(new[0],p)
  self.assertNotEqual([x["id"] for x in old],[x["id"] for x in new])
  reserved=ma_unified.diverse_leads(ranked,v,p,("b:user",),{"a:user":.1})
  self.assertEqual(len(reserved),2);self.assertNotIn(b,reserved)
if __name__=="__main__":unittest.main()
