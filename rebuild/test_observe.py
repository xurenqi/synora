import io
import json
import tempfile
import threading
import unittest
import uuid

from rebuild.chat import Chat, make_app
from rebuild import observe, ace
from synora.runtime import Reply


class Capture:
    name="DeepSeek"
    model="mock"
    def __init__(self):
        self.requests=[]
    async def complete(self,messages):
        self.requests.append(messages)
        return Reply("好。",{"prompt_tokens":10,"completion_tokens":2,"total_tokens":12,"prompt_cache_hit_tokens":6})


class ObserveTests(unittest.TestCase):
    def test_observation_and_quote(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Capture()
            chat=Chat(root,[ds])
            session=chat.create("owner")
            first=uuid.uuid4().hex
            self.assertEqual(observe.snapshot(chat,"owner",session,first)["state"],"not_started")
            chat.send("owner",session,first,"DeepSeek","原始消息")
            snap=observe.snapshot(chat,"owner",session,first)
            self.assertEqual(snap["state"],"done")
            self.assertEqual(snap["answer"],"好。")
            self.assertEqual(snap["call_count"],1)
            self.assertEqual(snap["usage"]["total_tokens"],12)
            self.assertEqual(snap["usage"]["cache_hit_ratio"],.6)
            self.assertIsNotNone(snap["finished"])
            self.assertGreaterEqual(snap["elapsed"],0)
            self.assertGreaterEqual(snap["stages"][0]["elapsed"],0)
            with self.assertRaises(KeyError):
                observe.snapshot(chat,"other",session,first)
            second=uuid.uuid4().hex
            quote={"turn":first,"role":"ai"}
            chat.send("owner",session,second,"DeepSeek","继续说",quote)
            self.assertIn("好。",ds.requests[-1][-1]["content"])
            self.assertEqual(chat.history("owner",session)[-1]["prompt"],"继续说")
            self.assertEqual(chat.history("owner",session)[-1]["quote"]["body"],"好。")
            self.assertEqual(chat.send("owner",session,second,"DeepSeek","继续说",quote)["answer"],"好。")
            self.assertEqual(len(ds.requests),2)
            from synora.store import Conflict
            with self.assertRaises(Conflict):
                chat.send("owner",session,second,"DeepSeek","继续说")
            different=chat.create("owner")
            with self.assertRaises(KeyError):
                chat.send("owner",different,uuid.uuid4().hex,"DeepSeek","引用",quote)
            with self.assertRaises(ValueError):
                chat.send("owner",session,uuid.uuid4().hex,"DeepSeek","引用",{**quote,"body":"伪造"})

    def test_model_usage_is_separate_and_weighted_from_real_receipts(self):
        class Aux(Capture):
            name="Qwen"
            model="aux-model"
            async def complete(self,messages):
                return Reply('{"context":"","need":""}',{"prompt_tokens":30,"completion_tokens":3,
                    "total_tokens":33,"prompt_tokens_details":{"cached_tokens":3}})
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[Capture(),Aux()],independent_environment=True,automatic_feedback=False)
            owner="owner";session=chat.create(owner);turn=uuid.uuid4().hex
            ace.save_settings(chat.store,owner,"manual","B",False)
            self.assertEqual(chat.send(owner,session,turn,"DeepSeek","你好")["state"],"done")
            snap=observe.snapshot(chat,owner,session,turn)
            groups={p["provider"]:p for p in snap["usage_by_model"]}
            self.assertEqual(snap["call_count"],2)
            self.assertEqual(groups["Qwen"]["model"],"aux-model")
            self.assertEqual(groups["Qwen"]["call_count"],1)
            self.assertEqual(groups["Qwen"]["usage"]["input_tokens"],30)
            self.assertEqual(groups["Qwen"]["usage"]["output_tokens"],3)
            self.assertEqual(groups["Qwen"]["usage"]["cache_hit_ratio"],.1)
            self.assertEqual(groups["Qwen"]["usage"]["cache_miss_tokens"],27)
            self.assertEqual(groups["DeepSeek"]["usage"]["cache_hit_ratio"],.6)
            self.assertEqual(snap["usage"]["total_tokens"],45)
            self.assertEqual(snap["usage"]["cache_hit_ratio"],9/40)
            self.assertNotIn("usage_by_model",observe.public_projection(snap))
            self.assertNotIn("usage",observe.public_projection(snap))

    def test_missing_model_usage_does_not_erase_other_model_statistics(self):
        known={"input_tokens":10,"output_tokens":2,"total_tokens":12,"cache_hit_tokens":6,"cache_miss_tokens":4}
        unknown={k:None for k in known}
        self.assertEqual(observe.sum_usage([known])["cache_hit_ratio"],.6)
        self.assertIsNone(observe.sum_usage([known,unknown])["cache_hit_ratio"])
        self.assertIsNone(observe.sum_usage([unknown])["total_tokens"])

    def test_reasoning_metrics_are_observed_and_owner_only(self):
        from synora.calls import reasoning_usage
        class Thinking(Capture):
            thinking="enabled"
            async def complete(self,messages):
                return Reply("答复",{"prompt_tokens":10,"completion_tokens":12,"total_tokens":22,
                    "completion_tokens_details":{"reasoning_tokens":9}})
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[Thinking()])
            sid=chat.create("owner");turn=uuid.uuid4().hex
            chat.send("owner",sid,turn,"DeepSeek","合成测试")
            snap=observe.snapshot(chat,"owner",sid,turn)
            self.assertEqual(snap["stages"][0]["thinking_mode"],"enabled")
            self.assertEqual(snap["stages"][0]["reasoning_tokens"],9)
            self.assertEqual(snap["stages"][0]["usage"]["output_tokens"],12)
            self.assertNotIn("reasoning_tokens",repr(observe.public_projection(snap)))
            self.assertEqual(snap["memory_operations"],[])
        for value in (None,{},{"completion_tokens_details":{"reasoning_tokens":True}},
                      {"completion_tokens":4,"completion_tokens_details":{"reasoning_tokens":5}}):
            self.assertIsNone(reasoning_usage(value))
        self.assertEqual(reasoning_usage({"completion_tokens_details":{"reasoning_tokens":0}}),0)

    def test_auxiliary_diagnostics_counts_only(self):
        from rebuild import cognitive_prompts as cp
        data={"user_message":"合成提问","auxiliary_context":[
            {"source":"previous_cognition","content":"不得展示原文"},
            {"source":"previous_cognition","content":"不得展示原文2"},
            {"source":"assistant_memory_task","content":"不得展示操作"},
            {"source":"unknown internal value","content":"不得展示其他"}],
            "known_context":{"ma_candidates":[{"role":"user","quote":"不得展示候选原文"}]}}
        view=cp.context_view([{"role":"system","content":"test"},{"role":"user","content":json.dumps(data)}],"rebuild-cognition-preflight")
        self.assertEqual(view["auxiliary_overview"],{"previous_cognition":2,"assistant_memory_task":1,"other":1})
        self.assertIn("auxiliary_context",view["omitted_fields"])
        self.assertNotIn("不得展示",repr(view))
        self.assertNotIn("unknown internal value",repr(view))

    def test_pending_observable_without_waiting_for_reply(self):
        class Blocking(Capture):
            async def complete(self,messages):
                entered.set()
                if not release.wait(5):
                    raise RuntimeError("test timeout")
                return await super().complete(messages)
        entered,release=threading.Event(),threading.Event()
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[Blocking()])
            session=chat.create("owner")
            turn=uuid.uuid4().hex
            worker=threading.Thread(target=chat.send,args=("owner",session,turn,"DeepSeek","你好"))
            worker.start()
            try:
                self.assertTrue(entered.wait(3))
                snap=observe.snapshot(chat,"owner",session,turn)
                self.assertEqual(snap["state"],"pending")
                self.assertIsNone(snap["answer"])
                self.assertEqual(snap["stages"][0]["status"],"pending")
                self.assertIsNone(snap["usage"]["total_tokens"])
                with chat.store.transaction(write=False) as db:
                    seq=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(turn,)).fetchone()[0]
                chat.store.emit("rebuild.cognition.request",{"chat_event":seq,"need":"查询公开天气","secret":"not exposed"},"owner")
                chat.store.emit("rebuild.cognition.observed",{"chat_event":seq,"tool":"weather","result":{"private":"not exposed"}},"owner")
                chat.store.emit("rebuild.cognition.summary",{"chat_event":seq,"summary":"wrong owner"},"other")
                snap=observe.snapshot(chat,"owner",session,turn)
                raw=json.dumps(snap,ensure_ascii=False)
                self.assertIn("查询公开天气",raw)
                self.assertNotIn("not exposed",raw)
                self.assertNotIn("wrong owner",raw)
            finally:
                release.set()
                worker.join(5)
            self.assertFalse(worker.is_alive())
            self.assertEqual(observe.snapshot(chat,"owner",session,turn)["state"],"done")

    def test_http_owner_scope(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[Capture()])
            sid=chat.create("owner")
            tid=uuid.uuid4().hex
            app=make_app(chat,lambda env:env.get("HTTP_TEST_ID"),"https://example.test")
            def get(owner,session,turn):
                status=[]
                body=app({"REQUEST_METHOD":"GET","PATH_INFO":"/api/observe/"+session+"/"+turn,
                          "HTTP_TEST_ID":owner,"wsgi.input":io.BytesIO(b"")},
                         lambda s,h:status.append(s))
                return status[0],json.loads(b"".join(body))
            self.assertEqual(get(None,sid,tid)[0],"401 Unauthorized")
            self.assertEqual(get("other",sid,tid)[0],"404 Not Found")
            self.assertEqual(get("owner",sid,tid)[1]["state"],"not_started")


if __name__=="__main__":
    unittest.main()
