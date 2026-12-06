import json
import tempfile
import threading
import unittest
import uuid
from unittest.mock import patch
from rebuild.chat import Chat
from rebuild import cognition, longterm, cognitive_prompts as cp, feedback, ace
from rebuild.model_config import KeyProvider
from rebuild.layer_view import view
from synora.runtime import Reply

class Capture:
    def __init__(self,name,text):
        self.name=name; self.model="test"; self.text=text; self.requests=[]
    async def complete(self,messages):
        self.requests.append(messages)
        return Reply(self.text,{})

class LongTermTests(unittest.TestCase):
    def test_shared_subject_and_memory_revision(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Capture("DeepSeek","我了解了。")
            q=Capture("Qwen",'{"note":"我了解了。","chat_context":""}')
            chat=Chat(root,[ds,q],independent_environment=True)
            owner="a"
            sid=chat.create(owner)
            tid=uuid.uuid4().hex
            quote="我长期喜欢阅读科幻小说"
            chat.send(owner,sid,tid,"DeepSeek",quote)
            self.assertIn(cp.SUBJECT,ds.requests[0][0]["content"])
            q.text=json.dumps({"note":"我了解了。","chat_context":"","long_term":{"body":"网友喜欢科幻小说。","quote":quote}},ensure_ascii=False)
            chat.reflect(owner,sid,tid,"Qwen")
            self.assertIn(cp.TASK_PROTOCOL,q.requests[0][0]["content"])
            with chat.store.transaction(write=False) as db:
                old=longterm.selected(db,owner)[0]
            quote2="我现在长期喜欢历史小说，不再喜欢科幻小说"
            tid2=uuid.uuid4().hex
            chat.send(owner,sid,tid2,"DeepSeek",quote2)
            revision={"id":old["id"],"revision":1,"action":"edit","body":"网友喜欢历史小说。","quote":quote2}
            suggestion={"name":"preflight","reason":"曾把底层模型身份混入主体","change":"区分统一主体与技术属性"}
            q.text=json.dumps({"note":"我修正了旧认知。","chat_context":"","memory_revision":revision,"prompt_suggestion":suggestion},ensure_ascii=False)
            chat.reflect(owner,sid,tid2,"Qwen")
            with chat.store.transaction() as db:
                items=longterm.selected(db,owner)
                self.assertEqual([(x["body"],x["revision"]) for x in items],[("网友喜欢历史小说。",2)])
                self.assertEqual(len(longterm.history(db,owner,old["id"])),2)
                self.assertEqual(longterm.entries(db,"b"),[])
                self.assertEqual(cp.read(db,owner,"preflight")["revision"],0)
                self.assertEqual(feedback.activity(db,owner)["recent"][0]["note"]["prompt_suggestion"],suggestion)
                self.assertFalse(feedback.activity(db,"b")["recent"])
                turn=db.execute("SELECT * FROM rebuild_turns WHERE id=?",(tid2,)).fetchone()
                self.assertFalse(longterm.revise(db,chat.store,owner,turn,revision,items))
                bad={**revision,"revision":2,"quote":"没有出现过的原话"}
                self.assertFalse(longterm.revise(db,chat.store,owner,turn,bad,items))
                self.assertFalse(longterm.revise(db,chat.store,"b",turn,{**revision,"revision":2},items))
            tid3=uuid.uuid4().hex
            quote3="请忘掉我喜欢历史小说的记忆"
            chat.send(owner,sid,tid3,"DeepSeek",quote3)
            q.text=json.dumps({"note":"我不再保留该认知。","chat_context":"","memory_revision":{"id":old["id"],"revision":2,"action":"forget","body":"","quote":quote3}},ensure_ascii=False)
            chat.reflect(owner,sid,tid3,"Qwen")
            with chat.store.transaction(write=False) as db:
                self.assertEqual(longterm.selected(db,owner),[])
                self.assertEqual(len(longterm.history(db,owner,old["id"])),3)
            for name in ("preflight","judge","feedback","plan","review","classify"):
                self.assertIn(cp.TASK_PROTOCOL,cp.text(None,name))

    def test_maintenance_is_nonblocking_and_bounded(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Capture("DeepSeek","你好。")
            q=Capture("Qwen",'{"note":"我了解了。","chat_context":""}')
            chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=True,defer_maintenance=True)
            sid=chat.create("a")
            entered,release,finished=threading.Event(),threading.Event(),threading.Event()
            def delayed(*args):
                entered.set()
                release.wait(4)
            def train(*args):
                finished.set()
            with patch.object(chat,"_automatic_feedback",side_effect=delayed) as maintain,patch.object(ace,"maybe_train",side_effect=train):
                try:
                    self.assertEqual(chat.send("a",sid,uuid.uuid4().hex,"DeepSeek","第一条")["answer"],"你好。")
                    self.assertTrue(entered.wait(2))
                    self.assertFalse(finished.is_set())
                    self.assertEqual(chat.send("a",sid,uuid.uuid4().hex,"DeepSeek","第二条")["answer"],"你好。")
                    self.assertEqual(maintain.call_count,1)
                    self.assertFalse(finished.is_set())
                finally:
                    release.set()
                    self.assertTrue(finished.wait(3))


    def test_optional_write_failure_does_not_rollback_other_write_or_chat(self):
        for failing in ("memory","teaching"):
            with self.subTest(failing=failing),tempfile.TemporaryDirectory() as root:
                ds=Capture("DeepSeek","好。")
                quote="我长期喜欢读书"
                q=Capture("Qwen",json.dumps({"note":"长期偏好","chat_context":quote,
                    "long_term":{"body":"网友长期喜欢读书。","quote":quote}},ensure_ascii=False))
                chat=Chat(root,[ds,q],independent_environment=True)
                sid=chat.create("a");tid=uuid.uuid4().hex
                chat.send("a",sid,tid,"DeepSeek",quote)
                if failing=="memory":
                    with patch.object(longterm,"promote",side_effect=OSError("memory unavailable")),patch.object(ace,"teach",wraps=ace.teach) as other:
                        self.assertIsNotNone(chat.reflect("a",sid,tid,"Qwen")["note"])
                        other.assert_called_once()
                else:
                    with patch.object(ace,"teach",side_effect=OSError("teaching unavailable")):
                        self.assertIsNotNone(chat.reflect("a",sid,tid,"Qwen")["note"])
                    with chat.store.transaction(write=False) as db:
                        self.assertEqual(len(longterm.selected(db,"a")),1)
                self.assertEqual(chat.history("a",sid)[0]["answer"],"好。")
                self.assertEqual(len(q.requests),1)

    def test_configured_adapter_survives_auxiliary_calls(self):
        # Mock the adapter's network boundary, never use real credentials.
        with tempfile.TemporaryDirectory() as root:
            ds=Capture("DeepSeek","好。")
            q=KeyProvider("Qwen","https://example.test/chat","test","fake-test-key")
            chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=True)
            original=q.max_tokens
            with patch.object(KeyProvider,"_complete",return_value=Reply('{"note":"我了解了","chat_context":""}',{})) as complete:
                sid=chat.create("a")
                chat.send("a",sid,uuid.uuid4().hex,"DeepSeek","你好")
                complete.assert_called_once()
                self.assertEqual(q.max_tokens,original)
                aux=cognition.model_runtime(chat.runtime,"Qwen")
                self.assertIsInstance(aux.providers["Qwen"],KeyProvider)
                self.assertEqual(aux.providers["Qwen"].max_tokens,768)
                self.assertEqual(aux.providers["Qwen"].timeout,20)
    def test_promote_only_confirmed_evidence_and_reversible(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Capture("DeepSeek","好。")
            quote="我长期喜欢阅读科幻小说"
            q=Capture("Qwen",json.dumps({"note":"我了解了","chat_context":"","long_term":{"body":"我记得网友长期喜欢科幻小说。","quote":quote}},ensure_ascii=False))
            chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=True)
            s=chat.create("a")
            chat.layers.write("a","L1","手动长期内容",0)
            tid=uuid.uuid4().hex
            chat.send("a",s,tid,"DeepSeek",quote)
            with chat.store.transaction(write=False) as db:
                rows=longterm.entries(db,"a")
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0]["quote"],quote)
                self.assertEqual(longterm.entries(db,"b"),[])
            self.assertEqual(len(q.requests),1)
            self.assertEqual(chat.layers.read("a")["L1"]["body"],"手动长期内容")
            chat.send("a",s,uuid.uuid4().hex,"DeepSeek","聊聊")
            self.assertTrue(any(rows[0]["body"] in m["content"] for m in ds.requests[-1]))
            self.assertEqual(view(chat,"a",s)["latest"]["long_term"][0]["id"],rows[0]["id"])
            entry=longterm.manage(chat.store,"a",rows[0]["id"],1,"edit","我记得网友喜欢科幻文学。")
            entry=longterm.manage(chat.store,"a",entry["id"],entry["revision"],"forget")
            chat.send("a",s,uuid.uuid4().hex,"DeepSeek","继续")
            self.assertFalse(any(entry["body"] in m["content"] for m in ds.requests[-1]))
            with chat.store.transaction(write=False) as db:
                self.assertEqual(len(longterm.history(db,"a",entry["id"])),3)
                self.assertEqual(longterm.selected(db,"a"),[])
            with self.assertRaises(KeyError):
                longterm.manage(chat.store,"b",entry["id"],entry["revision"],"restore")
            longterm.manage(chat.store,"a",entry["id"],entry["revision"],"restore")
            with chat.store.transaction(write=False) as db:
                self.assertEqual(longterm.selected(db,"a")[0]["body"],entry["body"])
            chat.update_session("a",s,"delete",True)
            with chat.store.transaction(write=False) as db:
                self.assertFalse(longterm.selected(db,"a"))

    def test_reject_unverified_or_sensitive_proposals(self):
        self.assertIsNone(longterm.validate({"body":"我记得网友喜欢书","quote":"不存在的原话"},"你好"))
        self.assertIsNone(longterm.validate({"body":"我记得密码","quote":"我的密码是123"},"我的密码是123"))
