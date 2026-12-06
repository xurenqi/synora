import tempfile
import json
import os
import unittest
import uuid

from rebuild.chat import Chat
from rebuild import ace, cognition
from rebuild.layer_view import view
from rebuild.test_ace_dispatch import Recorder
from synora.context_budget import plan_context

def tid():
    return uuid.uuid4().hex

class CachePrefixTests(unittest.TestCase):
    def test_append_and_batch_cut_keep_all_archived_turns(self):
        with tempfile.TemporaryDirectory() as root:
            log=[]
            ds=Recorder("DeepSeek",["回复"]*52,log)
            chat=Chat(root,[ds],independent_environment=True)
            owner="owner"; session=chat.create(owner)
            ace.save_settings(chat.store,owner,"manual","A",False)
            for i in range(52):
                if i==35: # no in-memory state is required across restarts
                    chat=Chat(root,[ds],independent_environment=True)
                result=chat.send(owner,session,tid(),ds.name,"消息"+str(i))
                self.assertEqual(result["state"],"done")
                msgs=ds.requests[-1]
                history=msgs[1:-1]
                expected=i if i<30 else 10+(i-30)%20
                self.assertEqual(len(history),2*expected)
                self.assertEqual([m["content"] for m in history[::2]],["消息"+str(j) for j in range(i-expected,i)])
                if i and i not in (30,50):
                    self.assertEqual(msgs[:len(ds.requests[-2])],ds.requests[-2])
            self.assertEqual(len(chat.history(owner,session)),52)
            self.assertEqual(view(chat,owner,session)["archive_count"],52)
            self.assertEqual(view(chat,owner,session)["latest"]["retained"],11)
            self.assertEqual(len(view(chat,owner,session)["candidate"]),12)
            self.assertEqual(len(log),52)

    def test_routes_share_prefix_and_c_revision_preserves_first_request(self):
        with tempfile.TemporaryDirectory() as root:
            log=[]
            ds=Recorder("DeepSeek",["甲","乙","草稿","修订"],log)
            q=Recorder("Qwen",['{"context":"背景","need":""}','{"decision":"revise","reply":"","context":"核对","need":""}'],log)
            chat=Chat(root,[ds,q],independent_environment=True)
            owner="owner"; session=chat.create(owner)
            chat.layers.write(owner,"L1","固定身份",0)
            for route,prompt in (("A","甲问"),("B","乙问"),("C","丙问")):
                ace.save_settings(chat.store,owner,"manual",route,False)
                self.assertEqual(chat.send(owner,session,tid(),ds.name,prompt)["state"],"done")
            self.assertEqual(log,["DeepSeek","Qwen","DeepSeek","DeepSeek","Qwen","DeepSeek"])
            a,b,c,rev=ds.requests
            self.assertEqual(a[:2],b[:2])
            self.assertEqual(a[:2],c[:2])
            self.assertEqual(c[:-1],rev[:-2])
            self.assertEqual(b[:-1],c[:-3])
            self.assertFalse(any("本轮补充资料" in m["content"] for m in b))
            self.assertNotIn("核对",rev[-2]["content"])
            self.assertIn("草稿",rev[-2]["content"])
            self.assertEqual(b[-1]["content"],"乙问")
            self.assertEqual(rev[-1]["content"],"丙问")
            self.assertEqual([m["role"] for m in b[:2]],["system","system"])
            self.assertIn("不再输出新的认知需求",a[0]["content"])
            # Legacy final answers use the same stable prefix too.
            self.assertEqual(cognition._context_messages(a,{"need":""},final=True),a)

    def test_preflight_payload_reuses_history_prefix_and_keeps_question_last(self):
        with tempfile.TemporaryDirectory() as root:
            log=[]
            ds=Recorder("DeepSeek",["回答"]*4,log)
            q=Recorder("Qwen",['{"context":"","need":""}']*3,log)
            chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=False)
            owner="owner";session=chat.create(owner)
            ace.save_settings(chat.store,owner,"manual","A",False)
            chat.send(owner,session,tid(),ds.name,"初始背景"*100)
            ace.save_settings(chat.store,owner,"manual","B",False)
            for prompt in ("甲问","乙问","丙问"):
                self.assertEqual(chat.send(owner,session,tid(),ds.name,prompt)["state"],"done")
            self.assertEqual(len(q.requests),3)
            for before,after in zip(q.requests,q.requests[1:]):
                self.assertEqual(before[0],after[0])
                a,b=before[1]["content"],after[1]["content"]
                old,new=json.loads(a),json.loads(b)
                self.assertEqual(list(old)[0],"recent_context")
                self.assertEqual(list(new)[-1],"user_message")
                self.assertEqual(new["recent_context"][:len(old["recent_context"])],old["recent_context"])
                self.assertGreater(len(os.path.commonprefix([a,b])),400)
                self.assertNotEqual(old["user_message"],new["user_message"])
                self.assertIn("history_scope",new["known_context"])
            self.assertEqual(log,["DeepSeek"]+["Qwen","DeepSeek"]*3)

    def test_character_cap_batch_cut_without_losing_recent_reserve(self):
        pairs=[("u"*100,"a"*100)]*29
        plan=plan_context(recent=pairs,prompt="now",budget=5000,history_batch=20)
        self.assertEqual(plan.retained_turns,9)
        self.assertLessEqual(plan.units,5000)
        self.assertEqual(plan.omitted_turns,20)
        tight=plan_context(recent=pairs,prompt="now",budget=1300,history_batch=20)
        self.assertEqual(tight.retained_turns,5)
        tiny=plan_context(recent=pairs,prompt="now",budget=403,history_batch=20)
        self.assertEqual(tiny.retained_turns,2)
        default=plan_context(recent=pairs,prompt="now",budget=5000)
        self.assertEqual(default.retained_turns,24)

if __name__=="__main__":
    unittest.main()
