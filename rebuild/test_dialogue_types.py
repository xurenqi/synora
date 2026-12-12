import json,os,tempfile,time,unittest
from unittest.mock import patch
from rebuild import ace,dialogue_types as dt,cognitive_prompts as cp
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import Recorder,tid
from synora.runtime import Reply

def tagged(body,u=("提问",),a=("解答",)):
 return body+"\n"+dt.OPEN+json.dumps({"user":list(u),"ai":list(a)},ensure_ascii=False)+dt.CLOSE

class DialogueTypeTests(unittest.TestCase):
 def test_contract(self):
  self.assertEqual(dt.parse(tagged("答复")),("答复",{"user":["提问"],"ai":["解答"]}))
  for meta in ('{"user":["橘子"],"ai":[]}',
               '{"user":[],"ai":[],"owner":"other"}','{"user":[],"user":[],"ai":[]}',
               '{"user":"提问","ai":[]}', '{broken'):
   self.assertEqual(dt.parse("答复\n"+dt.OPEN+meta+dt.CLOSE),("答复",None))
  self.assertEqual(dt.parse(tagged("答复")+"\n"+dt.OPEN+"{}"+dt.CLOSE),("答复",None))
  literal="\x60\x60\x60\n"+tagged("例子")+"\n\x60\x60\x60"
  self.assertEqual(dt.parse(literal),(literal,None))
  self.assertEqual(dt.parse("普通文本"),("普通文本",None))
 def test_public_answer_summary(self):
  for mode in ("off","collect"):
   for thinking in ("enabled","disabled"):
    with self.subTest(mode=mode,thinking=thinking),tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_DIALOGUE_TYPES":mode}):
     log=[]
     basis="依据题目给定的条件。"
     footer=dt.SUMMARY_OPEN+json.dumps(basis,ensure_ascii=False)+dt.SUMMARY_CLOSE
     response="答复"
     if thinking=="enabled":response+="\n"+footer
     if mode=="collect":response=tagged(response)
     ds=Recorder("DeepSeek",[response],log);ds.thinking=thinking
     chat=Chat(root,[ds],independent_environment=True);sid=chat.create("u");turn=tid()
     ace.save_settings(chat.store,"u","manual","A",False)
     self.assertEqual(chat.send("u",sid,turn,ds.name,"你好")["answer"],"答复")
     row=chat.history("u",sid)[0]
     self.assertEqual(row.get("answer_summary"),basis if thinking=="enabled" else None)
     self.assertEqual(row["answer"],"答复")
     self.assertEqual(dt.summary_instructed(ds.requests[0]),thinking=="enabled")
     self.assertEqual(dt.instructed(ds.requests[0]),mode=="collect")
     self.assertFalse(dt.summary_instructed(dt.selector_context(ds.requests[0])))
     self.assertEqual(len(log),1)
     with self.assertRaises(KeyError):chat.history("foreign",sid)
     chat.update_session("u",sid,"delete",True)
     with self.assertRaises(KeyError):chat.history("u",sid)
 def test_transient_reasoning_display(self):
  from synora.runtime import CompatibleProvider, transient_reasoning
  class Provider(CompatibleProvider):
   def _complete(self,messages):
    return self._decode_reply({"choices":[{"message":{"content":"答复","reasoning_content":"synthetic reasoning <img>"}}],"usage":{}})
  for guest in (False,True):
   for thinking in ("enabled","disabled"):
    with self.subTest(guest=guest,thinking=thinking),tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_DIALOGUE_TYPES":"off"}):
     ds=Provider("DeepSeek","https://api.deepseek.com/chat/completions","deepseek-chat","FAKE",thinking=thinking)
     chat=Chat(root,[ds],independent_environment=True);sid=chat.create("u");turn=tid()
     ace.save_settings(chat.store,"u","manual","A",False)
     self.assertEqual(chat.send("u",sid,turn,ds.name,"你好",guest=guest)["answer"],"答复")
     self.assertNotIn("reasoning_content",chat.history("u",sid)[0])
     self.assertEqual(chat.history("u",sid,include_reasoning=True)[0].get("reasoning_content"),
                      "synthetic reasoning <img>" if not guest and thinking=="enabled" else None)
     with chat.store.transaction(write=False) as db:
      event=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(turn,)).fetchone()[0]
      self.assertNotIn("synthetic reasoning",db.execute("SELECT result FROM model_calls WHERE event_seq=? AND slot='rebuild-chat'",(event,)).fetchone()[0])
     with self.assertRaises(KeyError):chat.history("other",sid,include_reasoning=True)
     chat.update_session("u",sid,"delete",True)
     self.assertIsNone(transient_reasoning(chat.store,event,turn,"rebuild-chat"))
 def test_reasoning_shared_between_processes(self):
  import subprocess,sys
  from pathlib import Path
  from synora.runtime import _remember_reasoning, transient_reasoning, discard_reasoning
  from synora.store import Store
  if not Path("/dev/shm").is_dir():self.skipTest("Linux tmpfs unavailable")
  with tempfile.TemporaryDirectory() as root:
   store=Store(Path(root)/"test.sqlite3");event=1;turn=tid()
   _remember_reasoning(store,event,turn,"rebuild-chat","synthetic cross-worker result")
   code="import sys;from synora.store import Store;from synora.runtime import transient_reasoning;print(transient_reasoning(Store(sys.argv[1]),1,sys.argv[2],'rebuild-chat'))"
   try:
    child=subprocess.run([sys.executable,"-c",code,str(store.path),turn],check=True,capture_output=True,text=True,timeout=10)
    self.assertEqual(child.stdout.strip(),"synthetic cross-worker result")
    self.assertIsNone(transient_reasoning(store,event,tid(),"rebuild-chat"))
   finally:discard_reasoning(store,[event])
 def test_answer_summary_validation(self):
  packet=dt.SUMMARY_OPEN+'"依据题目。 "'+dt.SUMMARY_CLOSE
  self.assertEqual(dt.parse_summary("正文\n"+packet),("正文","依据题目。"))
  for value in ("", "x"*121, "<RECALL/>", "a\nb"):
   self.assertEqual(dt.parse_summary("正文\n"+dt.SUMMARY_OPEN+json.dumps(value)+dt.SUMMARY_CLOSE),("正文",None))
  self.assertEqual(dt.parse_summary("正文\n"+packet+"\n"+packet),("正文",None))
  literal="\x60\x60\x60\n"+packet+"\n\x60\x60\x60"
  self.assertEqual(dt.parse_summary(literal),(literal,None))
 def test_summary_final_answer_only(self):
  def output(body,basis):return tagged(body+"\n"+dt.SUMMARY_OPEN+json.dumps(basis,ensure_ascii=False)+dt.SUMMARY_CLOSE)
  with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_DIALOGUE_TYPES":"collect"}):
   log=[];ds=Recorder("DeepSeek",[output("初答","初答依据"),output("修订答复","最终依据")],log);ds.thinking="enabled"
   q=Recorder("Qwen",['{"decision":"revise","reply":"","context":"复核","need":"","ace_route":"C"}'],log)
   chat=Chat(root,[ds,q],independent_environment=True);sid=chat.create("u");turn=tid()
   cp.set_role(chat.store,"u",q.name,chat.runtime.providers)
   ace.save_settings(chat.store,"u","manual","C",False)
   self.assertEqual(chat.send("u",sid,turn,ds.name,"你好")["answer"],"修订答复")
   self.assertEqual(chat.history("u",sid)[0]["answer_summary"],"最终依据")
   self.assertTrue(all(dt.summary_instructed(m) for m in ds.requests))
   self.assertTrue(all("ANSWER_SUMMARY" not in x["content"] for m in q.requests for x in m))
   self.assertEqual(len(log),3)
 def test_compatible_metadata(self):
  cases=[
   ('< dialogue_types >{\n"user":[" 询 问 ","QUESTION","追问","未知"],\n"ai":["ＡＮＳＷＥＲ","解答"]\n}</ dialogue_types >',["提问","追问"],["解答"]),
   ('＜DIALOGUE_TYPES＞{"user":["queston","偏好","自述"],"ai":["explanaton"]}＜／DIALOGUE_TYPES＞',["提问","偏好","自述"],["解释"]),
   (dt.OPEN+'{"user":["闲聊","日常","讨论","情感"],"ai":["提问","提问"]}'+dt.CLOSE,["闲聊","日常","讨论"],["提问"]),
   (dt.OPEN+'{"user":["提问","提闻","个人记录","日常交流"],"ai":["回答"]}'+dt.CLOSE,["提问"],["解答"]),
   (dt.OPEN+'{"user":["agreement","objection","refusal"],"ai":["decision"]}'+dt.CLOSE,["同意","异议","拒绝"],["决策"]),
  ]
  for packet,u,a in cases:
   with self.subTest(packet=packet):
    self.assertEqual(dt.parse("正常正文\n"+packet),("正常正文",{"user":u,"ai":a}))
  for bad in ("提闻","追间","个人记录","日常交流","delete","disagreement","apple",""):
   self.assertIsNone(dt.canonical_label(bad),bad)
  self.assertEqual(dt.parse("正常正文\n"+dt.OPEN+"{bad\n保留这一句"),("正常正文\n保留这一句",None))
  self.assertEqual(dt.parse("普通文字 question、询问"),("普通文字 question、询问",None))
 def test_compatible_persistence(self):
  self.run_route("A",["答复\n< dialogue_types >{\n\"user\":[\"询问\",\"question\",\"未知\"],\"ai\":[\"ANSWER\"]\n}</ dialogue_types >"],[],"答复",1)
 def test_protocol_priority_and_selector_projection(self):
  from rebuild import cognition,layers,ace_memory_tasks as mt
  source=[{"role":"system","content":"身份\n\n"+layers.COGNITION_PROTOCOL+mt.protocol(False)},
          {"role":"system","content":"日常闲聊默认20字以内。"},
          {"role":"user","content":"你好","_source":"current_user"}]
  tagged_messages=dt.instruct(source)
  self.assertIn(dt.PROTOCOL,tagged_messages[0]["content"])
  self.assertIn(dt.TAGGED_RULE,tagged_messages[0]["content"])
  self.assertNotIn(dt.PLAIN_RULE,tagged_messages[0]["content"])
  self.assertEqual(tagged_messages[1:],source[1:])
  self.assertEqual(dt.instruct(tagged_messages),tagged_messages)
  self.assertEqual(dt.selector_context(tagged_messages),source)
  wire=cognition._dialogue_wire(tagged_messages)
  self.assertTrue(dt.instructed(wire))
  self.assertEqual(sum(m["role"]=="system" for m in wire),1)
  self.assertTrue(wire[0]["content"].endswith(dt.PROTOCOL))
  self.assertIn(source[1]["content"],wire[0]["content"])
  self.assertNotIn("普通回复不需要标记",wire[0]["content"])
  self.assertNotIn("无需表达标记",wire[0]["content"])
  self.assertNotIn("对外回复使用 <表达>",wire[0]["content"])
  self.assertNotIn("收到补充认知结果后直接给出最终回复",wire[0]["content"])
  self.assertEqual(wire[-1],{"role":"user","content":"你好"})
  selector=cognition._messages("selector",{"recent_context":tagged_messages[:-1],"user_message":"你好"})
  self.assertNotIn("DIALOGUE_TYPES",selector[1]["content"])
  self.assertIn(dt.PLAIN_RULE,selector[1]["content"])
  self.assertEqual(source[1]["content"],"日常闲聊默认20字以内。")
 def test_expanded_taxonomy(self):
  self.assertEqual(len(dt.TYPES),40)
  self.assertEqual(len(set(dt.TYPES)),40)
  self.assertTrue(set(("闲聊","日常","提问","解答","讨论","偏好","决策","修正","指令","情感"))<=set(dt.TYPES))
  for label in dt.TYPES:
   with self.subTest(label=label):
    self.assertIn(label,dt.PROTOCOL)
    self.assertEqual(dt.parse(tagged("正文",(label,),()))[1],{"user":[label],"ai":[]})
  self.assertIsNone(dt.parse(tagged("正文",("个人记录",),()))[1])
  self.assertEqual(dt.parse(tagged("正文",("回忆","追问","澄清"),("解释","建议","推测")))[1],
                   {"user":["回忆","追问","澄清"],"ai":["解释","建议","推测"]})
 def test_expanded_labels_persist(self):
  with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_DIALOGUE_TYPES":"collect"}):
   log=[];ds=Recorder("DeepSeek",[tagged("可能需要再核对。",("回忆","追问"),("推测","建议"))],log)
   chat=Chat(root,[ds],independent_environment=True);sid=chat.create("u");turn=tid()
   ace.save_settings(chat.store,"u","manual","A",False)
   self.assertEqual(chat.send("u",sid,turn,ds.name,"之前那个结果呢？")["answer"],"可能需要再核对。")
   self.assertEqual(len(log),1)
   with chat.store.transaction(write=False) as db:
    self.assertEqual(dt.read(db,"u",[turn]),{turn+":user":["回忆","追问"],turn+":ai":["推测","建议"]})
 def run_route(self,route,ds_outputs,q_outputs,expected,calls):
  with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_DIALOGUE_TYPES":"collect"}):
   log=[];ds=Recorder("DeepSeek",ds_outputs,log);q=Recorder("Qwen",q_outputs,log)
   chat=Chat(root,[ds,q],independent_environment=True)
   owner="u";sid=chat.create(owner);turn=tid()
   cp.set_role(chat.store,owner,q.name,chat.runtime.providers)
   ace.save_settings(chat.store,owner,"manual",route,False)
   result=chat.send(owner,sid,turn,ds.name,"你好吗？")
   self.assertEqual(result["answer"],expected);self.assertEqual(len(log),calls)
   for request in ds.requests:
    systems=[m["content"] for m in request if m["role"]=="system"]
    self.assertEqual(len(systems),1)
    self.assertTrue(systems[0].endswith(dt.PROTOCOL))
    self.assertNotIn(dt.PLAIN_RULE,systems[0])
    self.assertNotIn("对外回复使用 <表达>",systems[0])
   self.assertTrue(all("DIALOGUE_TYPES" not in m["content"] for request in q.requests for m in request))
   self.assertEqual(chat.history(owner,sid)[0]["answer"],expected)
   self.assertEqual(chat.send(owner,sid,turn,ds.name,"你好吗？"),result);self.assertEqual(len(log),calls)
   with chat.store.transaction(write=False) as db:
    self.assertEqual(dt.read(db,owner,[turn]),{turn+":user":["提问"],turn+":ai":["解答"]})
    self.assertEqual(dt.read(db,"foreign",[turn]),{})
   chat.update_session(owner,sid,"delete",True)
   with chat.store.transaction(write=False) as db:self.assertEqual(dt.read(db,owner,[turn]),{})
   chat.update_session(owner,sid,"restore",True)
   with chat.store.transaction(write=False) as db:self.assertEqual(len(dt.read(db,owner,[turn])),2)
 def test_direct(self):
  self.run_route("A",[tagged("答复")],[],"答复",1)
 def test_preflight(self):
  self.run_route("B",[tagged("答复")],['{"context":"","need":""}'],"答复",2)
 def test_postjudge_pass(self):
  self.run_route("C",[tagged("答复")],['{"decision":"pass","reply":"答复","context":"","need":"","ace_route":"C"}'],"答复",2)
 def test_postjudge_revision(self):
  self.run_route("C",[tagged("初答",("日常",),("闲聊",)),tagged("答复")],
      ['{"decision":"revise","reply":"","context":"复核","need":"","ace_route":"C"}'],"答复",3)
 def test_disabled_and_missing(self):
  for mode,output in (("off","普通回复"),("collect","普通回复"),("collect","普通回复\n"+dt.OPEN+"bad")):
   with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_DIALOGUE_TYPES":mode}):
    log=[];ds=Recorder("DeepSeek",[output],log);chat=Chat(root,[ds],independent_environment=True)
    sid=chat.create("u");turn=tid();ace.save_settings(chat.store,"u","manual","A",False)
    self.assertEqual(chat.send("u",sid,turn,ds.name,"你好")["answer"],"普通回复")
    with chat.store.transaction(write=False) as db:self.assertEqual(dt.read(db,"u",[turn]),{})
    self.assertEqual(any(dt.PROTOCOL in m["content"] for m in ds.requests[0]),mode=="collect")
    self.assertEqual(len(log),1)
 def test_recovery_without_call(self):
  with tempfile.TemporaryDirectory() as root:
   ds=Recorder("DeepSeek",[],[]);chat=Chat(root,[ds],independent_environment=True)
   sid=chat.create("u");turn=tid()
   with chat.store.transaction() as db:
    event=chat.store._event(db,"rebuild.chat.requested",{"session":sid,"turn":turn,"dialogue_types_version":1},"u")
    db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,NULL,'pending',?)",(turn,sid,event,ds.name,"你好",time.time()))
   ticket,_=chat.runtime.calls.begin(event,ds,"rebuild-chat",[{"role":"user","content":"你好"}])
   chat.runtime.calls.finish(event,ds,"rebuild-chat",ticket,reply=Reply(tagged("答复"),{}))
   reopened=Chat(root,[ds],independent_environment=True)
   self.assertEqual(reopened.history("u",sid)[0]["answer"],"答复")
   with reopened.store.transaction(write=False) as db:self.assertEqual(len(dt.read(db,"u",[turn])),2)
   self.assertEqual(ds.requests,[])
 def test_other_provider_and_storage_failure(self):
  with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_DIALOGUE_TYPES":"collect"}):
   ds=Recorder("DeepSeek",[tagged("答复")],[]);q=Recorder("Qwen",["其他"],[])
   chat=Chat(root,[ds,q],independent_environment=True);sid=chat.create("u")
   ace.save_settings(chat.store,"u","manual","A",False)
   with patch.object(dt,"capture",side_effect=RuntimeError("optional")):
    self.assertEqual(chat.send("u",sid,tid(),ds.name,"你好")["answer"],"答复")
   turn=tid();self.assertEqual(chat.send("u",sid,turn,q.name,"你好")["answer"],"其他")
   with chat.store.transaction(write=False) as db:self.assertEqual(dt.read(db,"u",[turn]),{})
if __name__=="__main__":unittest.main()
