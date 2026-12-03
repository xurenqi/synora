import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from synora.chat import Chat
from synora.chat_activation import Activation, CONSUMER
from synora.chat_worker import configure, serve
from synora.events import EventConsumer
from synora.store import Store
from synora.shared_model_gateway import GatewayLedger, start, request, grant_active

MODEL="synthetic-model"
def data(key="a"*32):
    return {"id":key,"model":MODEL,"messages":[{"role":"user","content":"synthetic"}],
            "max_tokens":128,"structured":False}

def answer(payload):
    return {"choices":[{"finish_reason":"stop","message":{"content":"Synthetic response"}}],
            "usage":{"prompt_tokens":10,"completion_tokens":5,"total_tokens":15}}

class SharedGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.calls=[]
        self.enabled=True
        def complete(payload):
            self.calls.append(payload)
            return answer(payload)
        self.complete=complete

    async def test_receipts_restart_revoke_and_conflict(self):
        ledger=GatewayLedger(self.root,MODEL,self.complete,lambda:self.enabled)
        result=ledger.handle(data())
        reopened=GatewayLedger(self.root,MODEL,self.complete,lambda:self.enabled)
        self.assertEqual(reopened.handle(data()),result)
        self.assertEqual(len(self.calls),1)
        changed=data();changed["messages"][0]["content"]="different"
        with self.assertRaises(ValueError):reopened.handle(changed)
        self.enabled=False
        for key in ("a"*32,"b"*32):
            with self.assertRaises(PermissionError):reopened.handle(data(key))
        self.assertEqual(len(self.calls),1)

    async def test_unknown_effect_not_resent(self):
        def uncertain(payload):
            self.calls.append(payload)
            raise TimeoutError()
        ledger=GatewayLedger(self.root,MODEL,uncertain,lambda:True)
        with self.assertRaises(TimeoutError):ledger.handle(data())
        reopened=GatewayLedger(self.root,MODEL,self.complete,lambda:True)
        with self.assertRaises(RuntimeError):reopened.handle(data())
        self.assertEqual(len(self.calls),1)

    async def test_pending_receipt_never_resent_after_crash(self):
        ledger=GatewayLedger(self.root,MODEL,self.complete,lambda:True)
        from synora.shared_model_gateway import _encode
        import hashlib
        from contextlib import closing
        with closing(ledger._connect()) as db,db:
            db.execute("INSERT INTO requests VALUES(?,?,'pending',NULL,0)",("a"*32,hashlib.sha256(_encode(data()).encode()).hexdigest()))
        with self.assertRaises(RuntimeError):GatewayLedger(self.root,MODEL,self.complete,lambda:True).handle(data())
        self.assertEqual(self.calls,[])

    async def test_peer_denial_and_bad_grant(self):
        marker=self.root/"grant";marker.touch(mode=0o600)
        self.assertFalse(grant_active(marker)) # /tmp cannot be a root-managed grant parent.
        with patch("synora.shared_model_gateway.grant_active",return_value=True):
            stop,t=start(self.root,MODEL,self.complete,marker,peer=lambda *a:False)
            try:
                with self.assertRaises((OSError,RuntimeError)):
                    await asyncio.to_thread(request,self.root/"provider.sock",data())
            finally:
                stop.set();t.join(3)
        self.assertEqual(self.calls,[])

    async def test_worker_boundary_and_socket_receipt(self):
        root=self.root/"gateway";root.mkdir(mode=0o700)
        chat=Chat(Store(self.root/"chat.db"))
        human=chat.member("Human");ai=chat.member("Independent AI","ai");room=chat.room("Test",[human,ai])
        config={"providers":{"shared":{"kind":"shared","model":MODEL,"socket":str(root/"provider.sock"),"max_tokens":128}},"bindings":{ai:"shared"}}
        with self.assertRaises(PermissionError):configure(chat,config)
        router=configure(chat,config,allow_network=True)
        consumer=EventConsumer(chat.store,CONSUMER)
        chat.send(room,human,"old","old",target=ai)
        Activation(chat.store).initialize(consumer,config)
        ask=chat.send(room,human,"new","new",target=ai)
        with patch("synora.shared_model_gateway.grant_active",return_value=True):
            stop,t=start(root,MODEL,self.complete,self.root/"grant",peer=lambda *a:True)
            try:
                receipt=await serve(consumer,router)
                self.assertEqual(receipt["processed"],2)
                self.assertEqual(len(self.calls),1)
                hist=chat.history(room,human)
                self.assertEqual(hist[-1]["reply_to"],ask["seq"])
                self.assertEqual(hist[-1]["sender"],ai)
                self.assertEqual(len(chat.store.usage()),1)
                self.assertEqual(self.calls[0]["messages"][-1]["content"],"Human: new")
                self.assertNotIn("response_format",self.calls[0])
                self.assertEqual((await serve(consumer,router))["processed"],0)
            finally:
                stop.set();t.join(3)
        self.assertEqual(len(self.calls),1)

    async def test_existing_hosts_configuration_and_cache_counts(self):
        from synora.qwen_gateway import client
        from synora.shared_host_integration import integrate
        from synora.shared_model_gateway import clean_gateway_response
        from synora.calls import normalize_usage
        meta={"review":{"configured":True,"model":"qwen3.7-flash","protocol":"openai_chat","base_url":"https://dashscope.aliyuncs.com/compatible-mode/v1"}}
        seen=[]
        call=client(lambda:meta,lambda role,payload:(seen.append((role,payload)) or answer(payload)))
        call({"messages":[{"role":"user","content":"synthetic"}],"thinking":False,"response_format":{"type":"json_object"},"max_tokens":128})
        self.assertEqual(seen[0][0],"review")
        meta["review"]["model"]="changed"
        with self.assertRaises(RuntimeError):call({})
        self.assertEqual(len(seen),1)
        result=answer({});result["usage"]["prompt_tokens_details"]={"cached_tokens":6,"other":99}
        self.assertEqual(normalize_usage(clean_gateway_response(result)["usage"])["cache_hit_tokens"],6)
        source="""def invoke(name,args):
    return api('https://api.deepseek.com/chat/completions', config['placeholder'], 'POST', {'model':config['model'],'messages':[]})
if __name__ == '__main__':
    HTTPServer(('127.0.0.1',8000), Handler).serve_forever()
"""
        candidate=integrate(source,root="/synthetic/model",release="/synthetic/release",grant="/etc/synora/grant")
        self.assertIn(source.split("if __name__")[0],candidate)
        self.assertIn("# SYNORA_SHARED_GATEWAY_V1",candidate)
        self.assertTrue(candidate.endswith("    HTTPServer(('127.0.0.1',8000), Handler).serve_forever()\n"))
        with self.assertRaises(ValueError):integrate(candidate,root="/synthetic/model",release="/synthetic/release",grant="/etc/synora/grant")


    async def test_native_capability_denial_and_receipt_reopen(self):
        from synora.shared_model_gateway import ENVELOPE_MODES
        import json
        mode=ENVELOPE_MODES[0]
        d={**data(),"decision_envelope":mode}
        with self.assertRaises(PermissionError):
            GatewayLedger(self.root,MODEL,self.complete,lambda:True).handle(d)
        self.assertEqual(self.calls,[])
        def envelope(payload):
            self.calls.append(payload)
            return {"choices":[{"finish_reason":"tool_calls","message":{"content":None,
                "tool_calls":[{"id":"fixture","type":"function","function":{"name":"synora_reply_v1",
                "arguments":json.dumps({"reply":"answer","remember":True})}}]}}],"usage":{"total_tokens":20}}
        def open_ledger():
            return GatewayLedger(self.root,MODEL,self.complete,lambda:self.enabled,
                                 envelope_mode=mode,envelope_complete=envelope)
        ledger=open_ledger()
        for invalid in ({**d,"tools":[]},{**d,"structured":True},{**d,"decision_envelope":ENVELOPE_MODES[1]},
                        {**d,"decision_envelope":"arbitrary"}):
            with self.assertRaises((ValueError,PermissionError)):ledger.handle(invalid)
        self.assertEqual(self.calls,[])
        result=ledger.handle(d)
        self.assertEqual(result,{"text":"answer","remember":True,"decision_detail":"yes","usage":{"total_tokens":20}})
        self.assertEqual(open_ledger().handle(d),result)
        self.assertEqual(len(self.calls),1)
        with self.assertRaises(ValueError):open_ledger().handle(data())
        self.enabled=False
        with self.assertRaises(PermissionError):open_ledger().handle(d)
        self.assertEqual(len(self.calls),1)

    async def test_native_invalid_and_timeout_no_implicit_fallback(self):
        mode="synora_reply_v1:forced"
        def envelope(payload):
            self.calls.append(payload)
            if len(self.calls)==1:
                return {"choices":[{"finish_reason":"stop","message":{"content":"我记下了。"}}],"usage":{"total_tokens":10}}
            raise TimeoutError("fixture")
        def ledger():
            return GatewayLedger(self.root,MODEL,self.complete,lambda:True,
                                 envelope_mode=mode,envelope_complete=envelope)
        a={**data(),"decision_envelope":mode}
        b={**data("b"*32),"decision_envelope":mode}
        self.assertEqual(ledger().handle(a),{"text":"我记下了。","remember":False,"decision_detail":"missing","usage":{"total_tokens":10}})
        self.assertEqual(ledger().handle(a)["decision_detail"],"missing")
        with self.assertRaises(TimeoutError):ledger().handle(b)
        with self.assertRaises(RuntimeError):ledger().handle(b)
        self.assertEqual(len(self.calls),2)
        self.assertTrue(all("tools" in p for p in self.calls))

    async def test_native_socket_peer_denied(self):
        mode="synora_reply_v1:forced"
        with patch("synora.shared_model_gateway.grant_active",return_value=True):
            stop,t=start(self.root,MODEL,self.complete,self.root/"grant",peer=lambda *a:False,
                         envelope_mode=mode,envelope_complete=self.complete)
            try:
                from synora.shared_model_gateway import probe
                self.assertFalse(probe(self.root/"provider.sock",MODEL,envelope=mode))
                with self.assertRaises((OSError,RuntimeError)):
                    await asyncio.to_thread(request,self.root/"provider.sock",{**data(),"decision_envelope":mode})
            finally:stop.set();t.join(3)
        self.assertEqual(self.calls,[])
