import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from rebuild import ace, observe
from rebuild.chat import Chat
from rebuild.model_config import KeyProvider
from rebuild.test_ace_dispatch import tid
from synora.runtime import CompatibleProvider, transient_reasoning

def chunk(delta=None, finish=None, usage=None):
    return b"data: "+json.dumps({"choices":[{"delta":delta or {},"finish_reason":finish}],
                                "usage":usage},ensure_ascii=False).encode()+b"\n\n"

class GatedResponse:
    def __init__(self,first,release,broken=False):
        self.first,self.release,self.broken=first,release,broken
        self.i=0
    def __enter__(self):return self
    def __exit__(self,*args):return False
    def readline(self,limit):
        self.i+=1
        if self.i==1:return chunk({"reasoning_content":"synthetic first"})
        if self.i==2:
            self.first.set()
            if not self.release.wait(10):raise TimeoutError("test gate")
            if self.broken:return b""
            return b": keep-alive\n"
        if self.i==3:return chunk({"reasoning_content":" second"})
        if self.i==4:return chunk({"content":"答复"})
        if self.i==5:return chunk(finish="stop",usage={"prompt_tokens":12,"completion_tokens":8,"total_tokens":20})
        if self.i==6:return b"data: [DONE]\n\n"
        return b""

class LiveReasoningTests(unittest.TestCase):
    def run_case(self,kind,broken=False):
        first,release=threading.Event(),threading.Event()
        fixture=GatedResponse(first,release,broken)
        requests=[]
        class Opener:
            def open(self,req,timeout):
                requests.append(json.loads(req.data))
                return fixture
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"FAKE":"fake-key","SYNORA_DIALOGUE_TYPES":"off"}),patch("synora.runtime.build_opener",return_value=Opener()):
            ds=(KeyProvider("DeepSeek","https://api.deepseek.com/chat/completions","deepseek-chat","fake-key","enabled")
                if kind=="key" else CompatibleProvider("DeepSeek","https://api.deepseek.com/chat/completions","deepseek-chat","FAKE",thinking="enabled"))
            chat=Chat(root,[ds],independent_environment=True)
            sid=chat.create("u");turn=tid()
            ace.save_settings(chat.store,"u","manual","A",False)
            with ThreadPoolExecutor(max_workers=1) as pool:
                future=pool.submit(chat.send,"u",sid,turn,ds.name,"你好")
                try:
                    self.assertTrue(first.wait(10))
                    self.assertFalse(future.done())
                    data=observe.snapshot(chat,"u",sid,turn,include_live_reasoning=True)
                    self.assertEqual(data["state"],"pending")
                    self.assertEqual(data["live_reasoning"]["text"],"synthetic first")
                    self.assertIsNone(data["answer"])
                    self.assertNotIn("live_reasoning",observe.snapshot(chat,"u",sid,turn))
                    self.assertNotIn("live_reasoning",observe.public_projection(data))
                    with self.assertRaises(KeyError):observe.snapshot(chat,"other",sid,turn,include_live_reasoning=True)
                finally:release.set()
                result=future.result(timeout=15)
            self.assertEqual(len(requests),1)
            self.assertTrue(requests[0]["stream"])
            self.assertTrue(requests[0]["stream_options"]["include_usage"])
            with chat.store.transaction(write=False) as db:
                event=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(turn,)).fetchone()[0]
                receipt=db.execute("SELECT status,result FROM model_calls WHERE event_seq=? AND slot='rebuild-chat'",(event,)).fetchone()
                if broken:
                    self.assertEqual(receipt["status"],"uncertain")
                    self.assertIsNone(receipt["result"])
                else:
                    self.assertNotIn("synthetic first",receipt["result"])
                    self.assertEqual(json.loads(receipt["result"])["usage"]["total_tokens"],20)
            if broken:
                self.assertIsNone(transient_reasoning(chat.store,event,turn,"rebuild-chat"))
                self.assertNotIn("reasoning_content",chat.history("u",sid,include_reasoning=True)[0])
            else:
                self.assertEqual(result["answer"],"答复")
                self.assertEqual(chat.history("u",sid,include_reasoning=True)[0]["reasoning_content"],"synthetic first second")
            chat.update_session("u",sid,"delete",True)

    def test_environment_adapter_stream(self):self.run_case("environment")
    def test_key_adapter_stream(self):self.run_case("key")
    def test_incomplete_stream_not_retried_or_retained(self):self.run_case("key",True)

if __name__=="__main__":unittest.main()
