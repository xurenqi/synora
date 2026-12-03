import json
import tempfile
import unittest
from pathlib import Path
from synora.decision_envelope import (DecisionEnvelopeProvider,FUNCTION_NAME,
    FALLBACK,request_fields,decode_result)
from synora.runtime import Runtime, Reply, MockProvider
from synora.store import Store,Conflict

def native(args,*,name=FUNCTION_NAME,finish="tool_calls",content=None):
    return {"choices":[{"finish_reason":finish,"message":{"content":content,
        "tool_calls":[{"id":"fixture-call","type":"function",
          "function":{"name":name,"arguments":args}}]}}],
        "usage":{"prompt_tokens":100,"completion_tokens":20,"total_tokens":120,
            "prompt_tokens_details":{"cached_tokens":40,"ignored":"private"},
            "ignored":"private"}}

class EnvelopeTests(unittest.TestCase):
    def test_fixed_schema(self):
        a=request_fields();b=request_fields(strict=True)
        self.assertEqual(a["tool_choice"],{"type":"function","function":{"name":FUNCTION_NAME}})
        self.assertEqual(len(a["tools"]),1)
        f=b["tools"][0]["function"]
        self.assertIs(f["strict"],True)
        self.assertNotIn("strict",a["tools"][0]["function"])
        self.assertEqual(set(f["parameters"]["required"]),{"reply","remember"})
        self.assertIs(f["parameters"]["additionalProperties"],False)
        f["parameters"]["properties"].clear()
        self.assertEqual(set(request_fields(strict=True)["tools"][0]["function"]["parameters"]["properties"]),{"reply","remember"})
        with self.assertRaises(ValueError):request_fields(strict=1)

    def test_positive_and_negative_natural_body(self):
        for yes in (True,False):
            body="你好！\n```cpp\nint a[2]={1,2};\n```"
            r=decode_result(native(json.dumps({"reply":body,"remember":yes})))
            self.assertEqual((r.text,r.remember,r.decision_detail),(body,yes,"yes" if yes else "no"))
            self.assertEqual(r.usage,{"prompt_tokens":100,"completion_tokens":20,"total_tokens":120,
                "prompt_tokens_details":{"cached_tokens":40}})

    def test_malformed_arguments_fail_closed(self):
        for raw in ('{"reply":"x","remember":"true"}','{"reply":"x","remember":1}',
                    '{"reply":"x","remember":true,"remember":false}',
                    '{"reply":"x","reply":"y","remember":true}',
                    '{"reply":"x","remember":true,"revision":2}',
                    '{"remember":true}','{"reply":" ","remember":true}',
                    '{"reply":"x","remember":true','[]','null',
                    '{"reply":"\\u0000","remember":true}',
                    '{"reply":"\\ud800","remember":true}',
                    json.dumps({"reply":"x"*12001,"remember":True}),
                    json.dumps({"reply":"汉"*6000,"remember":True})):
            with self.subTest(raw=raw[:80]):
                r=decode_result(native(raw))
                self.assertEqual((r.text,r.remember,r.decision_detail),(FALLBACK,False,"invalid"))

    def test_wrong_tool_multi_tool_truncated_and_mixed_output(self):
        args='{"reply":"ok","remember":true}'
        for v in (native(args,name="delete_file"),native(args,finish="length"),
                  native(args,content="uncontrolled text")):
            self.assertFalse(decode_result(v).remember)
            self.assertEqual(decode_result(v).decision_detail,"invalid")
        v=native(args);v["choices"][0]["message"]["tool_calls"]*=2
        self.assertEqual(decode_result(v).decision_detail,"invalid")
        v=native(args);v["choices"]*=2
        self.assertEqual(decode_result(v).decision_detail,"invalid")
        v=native(args);v["choices"][0]["message"]["function_call"]={}
        self.assertEqual(decode_result(v).decision_detail,"invalid")

    def test_plain_response_never_selects_cognition(self):
        for text in ("我记下了。","SYNORA_REMEMBER=YES","代码 {a[1]}"):
            r=decode_result({"choices":[{"finish_reason":"stop","message":{"content":text}}]})
            self.assertEqual((r.text,r.remember,r.decision_detail),(text,False,"missing"))
        self.assertEqual(decode_result({"choices":[]}).decision_detail,"invalid")

class EnvelopeLedgerTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_cached_decision_and_contract_fingerprint(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(Path(d)/"fixture.db")
            with store.transaction() as db:
                seq=store._event(db,"fixture",{},"test")
            messages=[{"role":"user","content":"synthetic preference"}]
            calls=[]
            async def transport(payload,*,request_id):
                calls.append((payload,request_id))
                return native('{"reply":"自然回复","remember":true}')
            rt=Runtime(store)
            p=DecisionEnvelopeProvider("fixture","fixture-model","mock:fixture",transport)
            rt.register_provider(p)
            r=await rt.respond("fixture",messages,event_seq=seq)
            self.assertEqual((r.text,r.remember,r.decision_detail),("自然回复",True,"yes"))
            self.assertEqual(len(calls),1)
            self.assertEqual(calls[0][0]["tools"],request_fields()["tools"])
            rt=Runtime(Store(Path(d)/"fixture.db"));rt.register_provider(p)
            self.assertEqual(await rt.respond("fixture",messages,event_seq=seq),r)
            self.assertEqual(len(calls),1)
            rt.register_provider(DecisionEnvelopeProvider("fixture","fixture-model","mock:fixture",transport,strict=True))
            with self.assertRaises(Conflict):await rt.respond("fixture",messages,event_seq=seq)
            self.assertEqual(len(calls),1)

    async def test_legacy_cached_receipt_shape_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(Path(d)/"fixture.db")
            with s.transaction() as db:seq=s._event(db,"fixture",{},"test")
            rt=Runtime(s);rt.register_provider(MockProvider())
            msgs=[{"role":"user","content":"ordinary"}]
            self.assertEqual(await rt.respond("mock",msgs,event_seq=seq),Reply("ordinary",{}))
            with s.transaction(write=False) as db:
                saved=json.loads(db.execute("select result from model_calls").fetchone()[0])
            self.assertEqual(saved,{"text":"ordinary","usage":{}})
            self.assertEqual(await rt.respond("mock",msgs,event_seq=seq),Reply("ordinary",{}))

    async def test_failed_transport_never_resent(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(Path(d)/"fixture.db")
            with s.transaction() as db:seq=s._event(db,"fixture",{},"test")
            calls=[]
            async def fail(payload,*,request_id):
                calls.append(request_id);raise TimeoutError("synthetic timeout")
            rt=Runtime(s);rt.register_provider(DecisionEnvelopeProvider("fixture","fixture-model","mock:fixture",fail))
            msgs=[{"role":"user","content":"synthetic"}]
            with self.assertRaises(TimeoutError):await rt.respond("fixture",msgs,event_seq=seq)
            with self.assertRaises(Conflict):await rt.respond("fixture",msgs,event_seq=seq)
            self.assertEqual(len(calls),1)
