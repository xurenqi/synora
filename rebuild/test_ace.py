import json
import tempfile
import unittest
import uuid
from rebuild.chat import Chat
from rebuild import ace,longterm
from rebuild.test_cognition import Sequence
from synora.store import Conflict

class AceTests(unittest.TestCase):
    def test_batch_teaches_and_promotes_older_source_without_extra_calls(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Sequence("DeepSeek","好。","明白。","当然。")
            q=Sequence("Qwen",json.dumps({"note":"观察了几轮","chat_context":"",
                "long_term":{"body":"我记得对方长期学习编程","quote":"我长期学习编程","ref":"1"},
                "ace_routes":[{"ref":"1","route":"A"},{"ref":"2","route":"B"},{"ref":"3","route":"C"},{"ref":"999","route":"A"},{"ref":"2","route":"unknown"}]},ensure_ascii=False))
            chat=Chat(root,[ds,q],independent_environment=True)
            owner="a"; session=chat.create(owner)
            ids=[uuid.uuid4().hex for _ in range(3)]
            for tid,prompt in zip(ids,["我长期学习编程","还记得上次说的吗","你怎么看"]):
                self.assertEqual(chat.send(owner,session,tid,"DeepSeek",prompt)["state"],"done")
            self.assertEqual(len(q.requests),0)
            outcome=chat.reflect(owner,session,ids[-1],"Qwen")
            self.assertEqual(outcome["state"],"done")
            self.assertEqual(len(q.requests),1)
            data=json.loads(q.requests[0][-1]["content"])
            self.assertEqual([r["user"] for r in data["recent_dialogue"]],["我长期学习编程","还记得上次说的吗","你怎么看"])
            self.assertEqual(set(data["ace_routes"]),{"A","B","C"})
            view=ace.view(chat.store,owner)
            self.assertEqual(view["sample_count"],3)
            self.assertEqual({s["turn"]:s["route"] for s in view["samples"]},dict(zip(ids,["A","B","C"])))
            self.assertEqual(view["predictions"][0]["scores"],{})
            self.assertEqual(ace.view(chat.store,"b")["sample_count"],0)
            with chat.store.transaction(write=False) as db:
                self.assertEqual(longterm.entries(db,owner)[0]["source_turn"],ids[0])
            ace.correct(chat.store,owner,ids[1],"C",1)
            with self.assertRaises(Conflict): ace.correct(chat.store,owner,ids[1],"B",1)
            self.assertEqual(ace.view(chat.store,owner)["samples"][1]["route"],"C")
            self.assertEqual(chat.reflect(owner,session,ids[-1],"Qwen"),outcome)
            self.assertEqual(len(q.requests),1)
            with self.assertRaises(KeyError): ace.correct(chat.store,"other",ids[1],"A",0)

    def test_training_prediction_route_versions_and_correction(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Sequence("DeepSeek",*(["好。"]*16))
            chat=Chat(root,[ds])
            owner="a"; session=chat.create(owner)
            ids=[]
            for i in range(12):
                tid=uuid.uuid4().hex;ids.append(tid)
                prompt="晚上好今天聊聊天" if i%2==0 else "请查询昨天的历史记录"
                chat.send(owner,session,tid,"DeepSeek",prompt)
                ace.correct(chat.store,owner,tid,"A" if i%2==0 else "B",0)
            model=ace.train(chat.store,owner)
            self.assertEqual(model["version"],1)
            self.assertEqual(model["agreement"],1.0)
            tid=uuid.uuid4().hex
            chat.send(owner,session,tid,"DeepSeek","晚上好今天聊聊天")
            p=ace.view(chat.store,owner)["predictions"][0]
            self.assertEqual(p["version"],1)
            self.assertGreater(p["scores"]["A"],p["scores"]["B"])
            # Adding a capability composition does not destroy existing trained heads.
            ace.save_route(chat.store,owner,"D","查找记忆",["memory_search","dialogue"],0)
            tid=uuid.uuid4().hex
            chat.send(owner,session,tid,"DeepSeek","请查询昨天的历史记录")
            self.assertGreater(ace.view(chat.store,owner)["predictions"][0]["scores"]["B"],.5)
            # Revised evidence invalidates old weights, but chat still works.
            ace.correct(chat.store,owner,ids[0],"B",1)
            tid=uuid.uuid4().hex
            chat.send(owner,session,tid,"DeepSeek","晚上好今天聊聊天")
            self.assertEqual(ace.view(chat.store,owner)["predictions"][0]["scores"],{})
            with self.assertRaises(Conflict): ace.activate(chat.store,owner,1)
            m=ace.train(chat.store,owner)
            self.assertEqual(m["version"],2)
            ace.save_route(chat.store,owner,"A","新直接路线",["memory_search","dialogue"],0)
            tid=uuid.uuid4().hex
            chat.send(owner,session,tid,"DeepSeek","晚上好今天聊聊天")
            self.assertEqual(ace.view(chat.store,owner)["predictions"][0]["scores"],{})
            self.assertEqual(len(ds.requests),16)
            self.assertEqual(ace.view(chat.store,"other")["versions"],[])

    def test_each_cognitive_call_can_teach_without_added_api_calls(self):
        for disagree in (False,True):
            with self.subTest(disagree=disagree), tempfile.TemporaryDirectory() as root:
                ds=Sequence("DeepSeek","我想查一下资料。","我查到了。")
                q=Sequence("Qwen",'{"thought":"","need":"查资料","reply":"","ace_route":"C"}',
                    '{"allow":true,"tool":"lookup","args":{},"ace_route":"C"}',
                    json.dumps({"usable":True,"context":"资料存在","ace_route":"B" if disagree else "C"},ensure_ascii=False))
                async def lookup(args): return {"available":True}
                chat=Chat(root,[ds,q],independent_environment=True,cognitive_tools={"lookup":("资料查询",lookup)})
                # Explicitly exercise the legacy cognition workflow in shadow mode.
                ace.save_settings(chat.store,"a","shadow",None,False)
                session=chat.create("a");turn=uuid.uuid4().hex
                self.assertEqual(chat.send("a",session,turn,"DeepSeek","还有资料吗")["answer"],"我查到了。")
                self.assertEqual((len(ds.requests),len(q.requests)),(2,3))
                for req in q.requests:
                    self.assertIn("ace_route",req[0]["content"])
                v=ace.view(chat.store,"a")
                self.assertEqual(sum(a["count"] for a in v["advice"]),3)
                self.assertEqual(v["sample_count"],0 if disagree else 1)
                if not disagree: self.assertEqual(v["samples"][0]["route"],"C")
