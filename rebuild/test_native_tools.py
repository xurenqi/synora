import io,json,os,tempfile,unittest
from unittest.mock import patch
from rebuild import ace,observe
from rebuild.chat import Chat
from rebuild.host import qwen_endpoint
from rebuild.model_config import ModelConfig,KeyProvider
from rebuild.test_ace_dispatch import tid
from synora.native_tools import native_messages,run_native

def stream(frames,finish,usage):
    rows=[{"choices":[{"delta":f,"finish_reason":None}]} for f in frames]
    rows.append({"choices":[{"delta":{},"finish_reason":finish}]})
    rows.append({"choices":[],"usage":usage})
    return io.BytesIO(b"".join(b"data: "+json.dumps(f,ensure_ascii=False).encode()+b"\n\n" for f in rows)+b"data: [DONE]\n\n")

def usage(n):
    return {"prompt_tokens":n,"completion_tokens":5,"total_tokens":n+5,
            "prompt_cache_hit_tokens":n-2,"prompt_cache_miss_tokens":2,
            "completion_tokens_details":{"reasoning_tokens":3}}

class NativeTests(unittest.TestCase):
    def fixture(self,frames):
        requests=[]
        class Opener:
            def open(self,req,timeout):
                requests.append(json.loads(req.data))
                return frames.pop(0)
        return requests,Opener()

    def first(self,name="current_time"):
        return stream([{"reasoning_content":"synthetic A"},
                       {"reasoning_content":" B"},
                       {"tool_calls":[{"index":0,"id":"call_1","type":"function",
                                      "function":{"name":name,"arguments":"{\"timezone\":"}}]},
                       {"tool_calls":[{"index":0,"function":{"arguments":"\"Asia/Shanghai\"}"}}]}],
                      "tool_calls",usage(10))

    def test_native_wire_and_accounting(self):
        requests,opener=self.fixture([self.first(),stream([{"reasoning_content":"synthetic C"},{"content":"答复"}],"stop",usage(20))])
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_DIALOGUE_TYPES":"off"}),patch("synora.native_tools.build_opener",return_value=opener):
            ds=KeyProvider("DeepSeek","https://api.deepseek.com/chat/completions","deepseek-chat","fixture-key","enabled")
            ds.native_mode="native"
            chat=Chat(root,[ds],independent_environment=True)
            sid=chat.create("u");turn=tid()
            ace.save_settings(chat.store,"u","manual","A",False)
            self.assertEqual(chat.send("u",sid,turn,ds.name,"现在几点")["answer"],"答复")
            self.assertEqual(len(requests),2)
            self.assertTrue(requests[0]["stream"])
            self.assertEqual(requests[0]["tools"],requests[1]["tools"])
            before=requests[0]["messages"]
            after=requests[1]["messages"]
            self.assertEqual(after[:-2],before)
            self.assertEqual(after[-2]["reasoning_content"],"synthetic A B")
            self.assertEqual(after[-2]["tool_calls"][0]["id"],"call_1")
            self.assertEqual(after[-1]["tool_call_id"],"call_1")
            self.assertEqual(json.loads(after[-1]["content"])["source"],"server_clock")
            row=chat.history("u",sid,include_reasoning=True)[0]
            self.assertEqual(row["reasoning_content"],"synthetic A B\n\nsynthetic C")
            self.assertEqual(row["answer"],"答复")
            self.assertNotIn("reasoning_content",chat.history("u",sid)[0])
            snap=observe.snapshot(chat,"u",sid,turn)
            self.assertEqual(snap["call_count"],2)
            self.assertEqual(snap["usage"]["input_tokens"],30)
            self.assertEqual(snap["usage"]["total_tokens"],40)
            self.assertEqual(snap["usage"]["cache_hit_tokens"],26)
            with chat.store.transaction(write=False) as db:
                event=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(turn,)).fetchone()[0]
                receipt=db.execute("SELECT result FROM model_calls WHERE event_seq=? AND slot='rebuild-chat'",(event,)).fetchone()[0]
                self.assertNotIn("synthetic A",receipt)
                self.assertEqual(json.loads(receipt)["usage"]["native_request_count"],2)
            chat.update_session("u",sid,"delete",True)

    def test_no_tool_uses_one_request(self):
        requests,opener=self.fixture([stream([{"reasoning_content":"synthetic"},{"content":"answer"}],"stop",usage(10))])
        ds=KeyProvider("DeepSeek","https://api.deepseek.com/chat/completions","deepseek-chat","fixture-key","enabled")
        with patch("synora.native_tools.build_opener",return_value=opener):
            reply=run_native(ds,[{"role":"user","content":"hello"}],lambda _:None)
        self.assertEqual(reply.text,"answer")
        self.assertEqual(reply.usage["native_request_count"],1)
        self.assertEqual(len(requests),1)

    def test_unknown_tool_and_budget_not_retried(self):
        ds=KeyProvider("DeepSeek","https://api.deepseek.com/chat/completions","deepseek-chat","fixture-key","enabled")
        for frames,expected in [([self.first("unknown")],1),([self.first(),self.first()],2)]:
            requests,opener=self.fixture(frames)
            with patch("synora.native_tools.build_opener",return_value=opener),self.assertRaises(ValueError):
                run_native(ds,[{"role":"user","content":"hello"}],lambda _:None)
            self.assertEqual(len(requests),expected)

    def test_old_history_does_not_fake_native_state(self):
        messages=[{"role":"system","content":"fixed"},{"role":"user","content":"old"},{"role":"assistant","content":"answer"},{"role":"user","content":"new"}]
        wire=native_messages(messages)
        self.assertEqual(wire[0],messages[0]);self.assertEqual(wire[-1],messages[-1])
        self.assertEqual(json.loads(wire[1]["content"].split("\n",1)[1]),messages[1:-1])
        self.assertFalse(any(m["role"]=="assistant" for m in wire))

    def test_mode_is_independent_of_thinking_and_persists(self):
        with tempfile.TemporaryDirectory() as root:
            cfg=ModelConfig(root,[],qwen_endpoint);chat=Chat(root,[])
            body={"provider":"DeepSeek","enabled":True,"model":"fixture","key":"fixture-key"}
            self.assertEqual(cfg.update(body,chat)["DeepSeek"]["native_mode"],"independent")
            x=cfg.update({**body,"native_mode":"native"},chat)["DeepSeek"]
            self.assertEqual((x["thinking"],x["native_mode"]),("disabled","native"))
            x=cfg.update({**body,"key":"","thinking":"enabled"},chat)["DeepSeek"]
            self.assertEqual((x["thinking"],x["native_mode"]),("enabled","native"))
            self.assertEqual(ModelConfig(root,[],qwen_endpoint).providers()[0].native_mode,"native")
            with self.assertRaises(ValueError):cfg.update({**body,"native_mode":"bad"},chat)
            self.assertEqual(cfg.update({**body,"native_mode":"independent"},chat)["DeepSeek"]["native_mode"],"independent")
            self.assertNotIn("fixture-key",repr(cfg.view()))

    def test_independent_mode_and_guest_do_not_use_native(self):
        for guest,thinking,mode in [(False,"enabled","independent"),(False,"disabled","native"),(True,"enabled","native")]:
            with self.subTest(guest=guest,thinking=thinking,mode=mode),tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_DIALOGUE_TYPES":"off"}):
                ds=KeyProvider("DeepSeek","https://api.deepseek.com/chat/completions","deepseek-chat","fixture-key",thinking)
                ds.native_mode=mode
                chat=Chat(root,[ds],independent_environment=True)
                sid=chat.create("u");turn=tid()
                ace.save_settings(chat.store,"u","manual","A",False)
                from synora.runtime import Reply
                with patch("synora.native_tools.run_native",side_effect=AssertionError("native path forbidden")),patch.object(ds,"_complete",return_value=Reply("答复",{})),patch.object(ds,"_complete_stream",return_value=Reply("答复",{})):
                    self.assertEqual(chat.send("u",sid,turn,ds.name,"你好",guest=guest)["answer"],"答复")

if __name__=="__main__":unittest.main()
