import json
import tempfile
import unittest
import uuid
from rebuild.chat import Chat
from rebuild import ace,longterm
from rebuild.test_cognition import Sequence
from synora.store import Conflict

class AceTests(unittest.TestCase):
    def test_shared_policy_preserves_account_private_sources(self):
        from rebuild import shared_policy, cognitive_prompts as cp
        with tempfile.TemporaryDirectory() as root:
            ds=Sequence("DeepSeek","owner reply","guest reply")
            chat=Chat(root,[ds])
            owner,guest="admin","friend"
            sid=chat.create(owner); gid=chat.create(guest)
            t1,t2=uuid.uuid4().hex,uuid.uuid4().hex
            chat.send(owner,sid,t1,"DeepSeek","owner private phrase")
            chat.send(guest,gid,t2,"DeepSeek","guest private phrase")
            ace.correct(chat.store,owner,t1,"A",0)
            ace.correct(chat.store,guest,t2,"B",0)
            weights={k:[0.0]*(ace.DIM+1) for k in ("A","B","C")}
            weights["B"][-1]=1.0
            result=ace.import_policy(chat.store,owner,{"schema":"synora.aco.policy.v1","feature_id":ace.FEATURE_ID,"dimension":ace.DIM,"parameters":weights,"routes":{k:{"revision":0,"steps":v["steps"]} for k,v in ace.ROUTES.items()}})
            ace.activate(chat.store,owner,result["version"])
            with chat.store.transaction() as db:
                shared_policy.bind(db,owner)
            cp.write(chat.store,owner,"preflight","system instruction",0)
            cp.set_role(chat.store,owner,"DeepSeek",["DeepSeek"])
            ace.save_settings(chat.store,owner,"auto",None,True)
            with chat.store.transaction() as db:
                p=ace.predict(db,guest,uuid.uuid4().hex,"guest question")
                self.assertEqual(p["version"],1)
                self.assertEqual(ace.choose_dispatch(db,guest,uuid.uuid4().hex,p,cognition_available=True)["route"],"B")
                self.assertEqual(cp.role(db,guest),"DeepSeek")
                self.assertEqual(cp.read(db,guest,"preflight")["body"],"system instruction")
                self.assertEqual(ace.settings(db,guest),ace.settings(db,owner))
            result=ace.maybe_train(chat.store,guest)
            self.assertEqual(result["updates"],2)
            self.assertEqual(result["version"],2)
            with chat.store.transaction() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM rebuild_ace_models WHERE owner=?",(guest,)).fetchone()[0],0)
                self.assertEqual(ace.predict(db,guest,uuid.uuid4().hex,"next")["version"],2)
            admin_view=ace.view(chat.store,owner)
            self.assertEqual(admin_view["sample_count"],2)
            self.assertEqual(admin_view["private_sample_count"],1)
            self.assertNotIn("guest private phrase",json.dumps(admin_view))
            self.assertNotIn("owner private phrase",json.dumps(ace.view(chat.store,guest)))
            with self.assertRaises(KeyError):
                chat.history(owner,gid)
            with self.assertRaises(KeyError):
                ace.correct(chat.store,owner,t2,"A",1)
            with self.assertRaises(Conflict):
                with chat.store.transaction() as db:
                    shared_policy.bind(db,guest)

    def test_close_ab_prefers_available_preflight_only(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[Sequence("DeepSeek")])
            owner="a"
            cases=[
                ({"A":.5044171160214667,"B":.4835368502259775,"C":.012046033752555948},True,"B","close_ab_prefer_b"),
                ({"A":.55,"B":.45,"C":0},True,"A","learned"),
                ({"A":.6,"B":.5},True,"A","learned"),
                ({"A":.56,"B":.44},True,"A","learned"),
                ({"A":.49,"B":.49,"C":.02},True,"B","close_ab_prefer_b"),
                ({"A":.45,"B":.50,"C":.05},True,"B","learned"),
                ({"A":.35,"B":.30,"C":.35+0.01},True,"C","learned"),
                ({"A":.51,"B":.49},False,"A","learned"),
                ({"A":.51,"C":.49},True,"A","learned"),
                ({},True,"A","cold_start"),
            ]
            for scores,available,route,reason in cases:
                with self.subTest(scores=scores,available=available),chat.store.transaction() as db:
                    got=ace.choose_dispatch(db,owner,uuid.uuid4().hex,{"version":10,"scores":scores},cognition_available=available)
                    self.assertEqual((got["route"],got["reason"]),(route,reason))
                    self.assertEqual(got["scores"],scores)
            ace.save_settings(chat.store,owner,"manual","A",False)
            with chat.store.transaction() as db:
                got=ace.choose_dispatch(db,owner,uuid.uuid4().hex,{"version":10,"scores":{"A":.51,"B":.49}},cognition_available=True)
                self.assertEqual((got["route"],got["reason"]),("A","manual"))
            ace.save_settings(chat.store,owner,"shadow",None,False)
            with chat.store.transaction() as db:
                got=ace.choose_dispatch(db,owner,uuid.uuid4().hex,{"version":10,"scores":{"A":.51,"B":.49}},cognition_available=True)
                self.assertEqual(got["reason"],"shadow")
            ace.save_settings(chat.store,owner,"auto",None,False)
            ace.save_route(chat.store,owner,"B","未接入的组合",["memory_search","dialogue"],0)
            with chat.store.transaction() as db:
                got=ace.choose_dispatch(db,owner,uuid.uuid4().hex,{"version":10,"scores":{"A":.51,"B":.49}},cognition_available=True)
                self.assertEqual((got["route"],got["reason"]),("A","learned"))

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
                    json.dumps({"usable":True,"fields":[["available"]],"ace_route":"B" if disagree else "C"},ensure_ascii=False))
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
