import json
import tempfile
import unittest
import uuid

from rebuild.chat import Chat
from rebuild import feedback
from synora.runtime import Reply
from synora.store import Conflict


class Capture:
    def __init__(self,name,reply):
        self.name=name
        self.model="test"
        self.reply=reply
        self.requests=[]
    async def complete(self,messages):
        self.requests.append(messages)
        return Reply(self.reply,{})


class CognitionManagementTests(unittest.TestCase):
    def test_manual_versions_and_real_context(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Capture("DeepSeek","你好。")
            q=Capture("Qwen",'{"note":"我认为话题适合继续","chat_context":"我记得正在谈书"}')
            chat=Chat(root,[ds,q],independent_environment=True)
            # A pre-upgrade L0 body has no previous snapshot. Preserve exactly that baseline.
            with chat.store.transaction() as db:
                db.execute("INSERT INTO rebuild_layers VALUES(?,?,?,?)",("a","L0","旧认知",4))
            self.assertEqual(chat.layers.write("a","L0","新认知",4)["revision"],5)
            managed=chat.layers.managed("a")
            self.assertEqual([v["body"] for v in managed["L0"]["history"]],["新认知","旧认知"])
            self.assertIsNone(managed["L0"]["history"][1]["created"])
            with self.assertRaises(Conflict):
                chat.layers.write("a","L0","过时",4)
            chat.layers.write("a","L0","旧认知",5)
            chat.layers.write("a","L1","长期记录",0)
            chat.layers.write("a","L2","供筛选的参考",0)
            chat.layers.write("a","temporary","手工补充的临时背景",0)
            chat.layers.write("a","needs","我建议关注天气资料",0)
            self.assertEqual(chat.layers.managed("b")["temporary"]["body"],"")
            sid=chat.create("a")
            tid=uuid.uuid4().hex
            chat.send("a",sid,tid,"DeepSeek","你好")
            text="\n".join(m["content"] for m in ds.requests[0])
            for phrase in ("旧认知","长期记录","手工补充的临时背景","我建议关注天气资料"):
                self.assertIn(phrase,text)
            self.assertNotIn("供筛选的参考",text)
            self.assertEqual(len(ds.requests),1)
            self.assertFalse(q.requests)
            chat.layers.write("a","temporary","更新后的背景",1)
            chat.reflect("a",sid,tid,"Qwen")
            data=json.loads(q.requests[0][-1]["content"])
            self.assertEqual(data["owner_supplement"]["temporary"],"手工补充的临时背景")
            self.assertEqual(data["owner_notes"],"供筛选的参考")
            with chat.store.transaction(write=False) as db:
                activity=feedback.activity(db,"a")
                self.assertEqual(activity["counts"]["valid"],1)
                self.assertEqual(activity["recent"][0]["note"]["body"],"我认为话题适合继续")
                self.assertEqual(feedback.activity(db,"b")["counts"]["valid"],0)
            self.assertEqual(chat.layers.managed("a")["temporary"]["body"],"更新后的背景")
            chat.send("a",sid,uuid.uuid4().hex,"DeepSeek","继续")
            text="\n".join(m["content"] for m in ds.requests[-1])
            self.assertIn("更新后的背景",text)
            self.assertNotIn("我记得正在谈书",text)
            with chat.store.transaction(write=False) as db:
                self.assertIsNone(feedback.selected_context(db,"a",__import__("time").time()))
            self.assertEqual(len(q.requests),1)
            chat.layers.write("a","temporary","",2)
            self.assertEqual(chat.layers.managed("a")["temporary"]["body"],"")

    def test_uncertain_feedback_not_fabricated(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Capture("DeepSeek","好。")
            chat=Chat(root,[ds],independent_environment=True)
            sid=chat.create("a")
            tid=uuid.uuid4().hex
            chat.send("a",sid,tid,"DeepSeek","你好")
            with chat.store.transaction() as db:
                seq=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(tid,)).fetchone()[0]
                db.execute("INSERT INTO model_calls VALUES(?,?,?,?,?,'uncertain',NULL,?,NULL)",
                    (seq,"Qwen",feedback.SLOT,"test","test",1.0))
            with chat.store.transaction(write=False) as db:
                data=feedback.activity(db,"a")
                self.assertEqual(data["counts"]["uncertain"],1)
                self.assertIsNone(data["recent"][0]["note"])
                self.assertEqual(feedback.perspectives(db,"a"),[])


    def test_editable_effective_base_and_reset(self):
        from rebuild.layers import DEFAULT_L0, COGNITION_PROTOCOL
        with tempfile.TemporaryDirectory() as root:
            ds=Capture("DeepSeek","你好。")
            q=Capture("Qwen",'{"note":"认知记录","chat_context":""}')
            chat=Chat(root,[ds,q],independent_environment=True)
            owner="a"
            base=chat.layers.managed(owner)["base_l0"]
            self.assertEqual(base["body"],DEFAULT_L0)
            self.assertEqual(base["source"],"default")
            self.assertEqual(base["revision"],0)
            self.assertEqual(base["protocol"],COGNITION_PROTOCOL)
            self.assertEqual(chat.layers.managed("b")["base_l0"]["body"],DEFAULT_L0)
            chat.layers.write(owner,"L0","独立补充",0)
            chat.layers.write(owner,"base_l0","我喜欢简短交流。",0)
            sid=chat.create(owner)
            tid=uuid.uuid4().hex
            chat.send(owner,sid,tid,"DeepSeek","你好")
            text="\n".join(m["content"] for m in ds.requests[-1])
            self.assertIn("我喜欢简短交流。",text)
            self.assertNotIn(DEFAULT_L0,text)
            self.assertIn("独立补充",text)
            self.assertIn(COGNITION_PROTOCOL,text)
            chat.layers.write(owner,"base_l0",DEFAULT_L0,1)
            chat.reflect(owner,sid,tid,"Qwen")
            observed=json.loads(q.requests[-1][-1]["content"])
            self.assertEqual(observed["identity_background"]["base_l0"],"我喜欢简短交流。")
            chat.send(owner,sid,uuid.uuid4().hex,"DeepSeek","继续")
            self.assertIn(DEFAULT_L0,ds.requests[-1][0]["content"])
            self.assertNotIn("我喜欢简短交流。",ds.requests[-1][0]["content"])
            self.assertEqual([v["body"] for v in chat.layers.managed(owner)["base_l0"]["history"]],
                [DEFAULT_L0,"我喜欢简短交流。",DEFAULT_L0])
            self.assertEqual(chat.layers.managed(owner)["L0"]["body"],"独立补充")
            chat.layers.write(owner,"base_l0","",2)
            chat.send(owner,sid,uuid.uuid4().hex,"DeepSeek","继续")
            self.assertNotIn(DEFAULT_L0,ds.requests[-1][0]["content"])
            self.assertIn(COGNITION_PROTOCOL,ds.requests[-1][0]["content"])
            self.assertEqual(chat.layers.managed("b")["base_l0"]["body"],DEFAULT_L0)
