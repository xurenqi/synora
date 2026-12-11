"""One bounded local semantic recall selected by the existing B preflight."""
import json
import os
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch
from rebuild import ace, cognition, ma_unified, observe
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import Recorder
from rebuild import cognitive_prompts as cp


class SecondaryContractTests(unittest.TestCase):
    def test_lookup_shape_and_single_budget(self):
        valid={"query":"我喜欢的水果"}
        self.assertEqual(cognition.preflight_packet({"ma_lookup":valid})["ma_lookup"],valid)
        for invalid in ({"query":" "},{"query":"a"},{"query":"x"*201},
                        {"query":"水果","owner":"other"}):
            result=cognition.preflight_packet({"ma_lookup":invalid})
            self.assertTrue(result["lookup_unavailable"])
            self.assertNotIn("ma_lookup",result)
        result=cognition.preflight_packet({"ma_lookup":valid,"time_lookup":{}})
        self.assertTrue(result["lookup_unavailable"])
        self.assertNotIn("ma_lookup",result)

    def test_capability_is_dynamic_not_system_prefix(self):
        messages=[{"role":"system","content":"固定"},{"role":"user","content":"再想想"}]
        a,_=cognition._preflight_messages(None,"再想想",messages,{}, {})
        b,_=cognition._preflight_messages(None,"再想想",messages,{}, {},ma_lookup_available=True)
        self.assertEqual(a[0],b[0])
        self.assertNotIn("ma_lookup_available",json.loads(a[1]["content"])["known_context"])
        self.assertTrue(json.loads(b[1]["content"])["known_context"]["ma_lookup_available"])
        self.assertIn("不猜测答案",b[0]["content"])


@unittest.skipUnless(os.getenv("SYNORA_MA_MODEL_CACHE"),"requires frozen BGE")
class SecondaryRecallTests(unittest.TestCase):
    def test_actual_chat_one_qwen_one_deepseek(self):
        with tempfile.TemporaryDirectory() as root:
            log=[]
            ds=Recorder("DeepSeek",["记住了。","不知道。","好。","不知道。","你喜欢橘子。"],log)
            q=Recorder("Qwen",[json.dumps({"context":"","need":"","ma_lookup":{"query":"我喜欢吃的水果"}},ensure_ascii=False)],log)
            chat=Chat(root,[ds,q],independent_environment=True,ma_shadow=True,ma_consume=True,ma_persist=True)
            owner="a"
            cp.set_role(chat.store,owner,q.name,chat.runtime.providers)
            ace.save_settings(chat.store,owner,"manual","A",False)
            old=chat.create(owner)
            first=uuid.uuid4().hex
            chat.send(owner,old,first,ds.name,"我喜欢橘子。")
            current=chat.create(owner)
            for phrase in ("我喜欢吃什么水果","你想想","我喜欢什么水果呀"):
                chat.send(owner,current,uuid.uuid4().hex,ds.name,phrase)
            ace.save_settings(chat.store,owner,"manual","B",False)
            req=uuid.uuid4().hex
            result=chat.send(owner,current,req,ds.name,"再想想")
            self.assertEqual(result["state"],"done")
            self.assertEqual(log[-2:],["Qwen","DeepSeek"])
            self.assertEqual(len(q.requests),1)
            self.assertTrue(json.loads(q.requests[0][1]["content"])["known_context"]["ma_lookup_available"])
            final="\n".join(m["content"] for m in ds.requests[-1])
            self.assertIn("我喜欢橘子。",final)
            self.assertIn("ma_secondary_recall",final)
            self.assertIn("historical_dialogue_not_verified_fact",final)
            snap=observe.snapshot(chat,owner,current,req)
            self.assertEqual(snap["ace_dispatch"]["route"],"B")
            self.assertEqual(snap["call_count"],2)
            print("secondary actual chat slots",[(s.get("provider"),s.get("label")) for s in snap["stages"] if s.get("kind")=="model"])

    def test_actual_a_route_recovery(self):
        with tempfile.TemporaryDirectory() as root:
            log=[]
            ds=Recorder("DeepSeek",["记住了。","不知道。","好。","不知道。",
                "<认知需求>查找我喜欢吃的水果</认知需求>","你喜欢橘子。"],log)
            q=Recorder("Qwen",[json.dumps({"allow":True,"tool":"ma_secondary_recall",
                "args":{"query":"我喜欢吃的水果"}},ensure_ascii=False)],log)
            chat=Chat(root,[ds,q],independent_environment=True,ma_shadow=True,ma_consume=True,ma_persist=True)
            owner="a"
            cp.set_role(chat.store,owner,q.name,chat.runtime.providers)
            ace.save_settings(chat.store,owner,"manual","A",False)
            old=chat.create(owner)
            chat.send(owner,old,uuid.uuid4().hex,ds.name,"我喜欢橘子。")
            current=chat.create(owner)
            for phrase in ("我喜欢吃什么水果","你想想","我喜欢什么水果呀"):
                chat.send(owner,current,uuid.uuid4().hex,ds.name,phrase)
            self.assertEqual(len(q.requests),0)
            req=uuid.uuid4().hex
            result=chat.send(owner,current,req,ds.name,"再想想")
            self.assertEqual(result["state"],"done")
            self.assertEqual(result["answer"],"你喜欢橘子。")
            self.assertEqual(log[-3:],["DeepSeek","Qwen","DeepSeek"])
            self.assertEqual(len(q.requests),1)
            self.assertIn("ma_secondary_recall",q.requests[0][-1]["content"])
            final="\n".join(m["content"] for m in ds.requests[-1])
            self.assertIn("我喜欢橘子。",final)
            self.assertIn("historical_dialogue_not_verified_fact",final)
            self.assertEqual(ds.requests[-1][-1]["content"],"再想想")
            snap=observe.snapshot(chat,owner,current,req)
            self.assertEqual(snap["ace_dispatch"]["route"],"A")
            self.assertEqual(snap["call_count"],3)
            self.assertEqual(chat.send(owner,current,req,ds.name,"再想想"),result)
            self.assertEqual(len(q.requests),1)

    def test_scope_deleted_and_visible(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[],independent_environment=True)
            def seed(owner,body):
                session=chat.create(owner)
                tid=uuid.uuid4().hex
                with chat.store.transaction() as db:
                    event=chat.store._event(db,"rebuild.chat.requested",{"turn":tid},owner)
                    db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?,?)",(tid,session,event,"DeepSeek",body,"好。","done",time.time()))
                return session,tid
            session,tid=seed("a","我喜欢橘子。")
            seed("b","我喜欢西瓜。")
            seed("a","我喜欢什么水果")
            seed("a","再想想")
            req=uuid.uuid4().hex
            def lookup(visible=()):
                return ma_unified.secondary_recall(chat.store,"a",req,"我喜欢吃的水果",
                    before=time.time(),visible=visible,archive=False)
            result=lookup()
            self.assertEqual([x["quote"] for x in result["evidence"]],["我喜欢橘子。"])
            self.assertEqual(lookup([tid])["evidence"],[])
            chat.update_session("a",session,"delete",True)
            self.assertEqual(lookup()["evidence"],[])


if __name__=="__main__":
    unittest.main()
