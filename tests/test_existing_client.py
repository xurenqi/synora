import unittest
from synora.existing_client import ExistingClientProvider

class ExistingClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_stateless_request_and_usage(self):
        seen=[]
        def call(request):
            seen.append(request)
            return {"choices":[{"finish_reason":"stop","message":{"content":"{\"no_change\":true}","tool_calls":[]}}],
                    "usage":{"prompt_tokens":12,"completion_tokens":5}}
        p=ExistingClientProvider("existing","model","https://example.invalid/v1",call,max_tokens=128)
        reply=await p.complete([{"role":"user","content":"synthetic"}])
        self.assertEqual(reply.text,'{"no_change":true}')
        self.assertEqual(reply.usage,{"prompt_tokens":12,"completion_tokens":5})
        self.assertEqual(seen,[{"messages":[{"role":"user","content":"synthetic"}],"max_tokens":128,
                               "thinking":False,"temperature":0.1,"response_format":{"type":"json_object"}}])
        with self.assertRaises(ValueError):
            await p.complete([{"role":"user","content":"synthetic","tools":[]}])
        self.assertEqual(len(seen),1)

    async def test_reject_incomplete_or_tool_response(self):
        for choice in [
            {"finish_reason":"length","message":{"content":"partial"}},
            {"finish_reason":"stop","message":{"content":"text","tool_calls":[{"id":"unexpected"}]}},
            {"finish_reason":"stop","message":{"content":None}},
        ]:
            p=ExistingClientProvider("existing","model","https://example.invalid",
                                     lambda req:{"choices":[choice]})
            with self.assertRaises(ValueError):
                await p.complete([{"role":"user","content":"synthetic"}])

    async def test_credential_free_metadata_and_budgets(self):
        for endpoint in ["http://example.invalid","https://user:secret@example.invalid","https://example.invalid/?q=value"]:
            with self.assertRaises(ValueError):
                ExistingClientProvider("existing","model",endpoint,lambda r:{})
        for budget in [0,4097,True]:
            with self.assertRaises(ValueError):
                ExistingClientProvider("existing","model","https://example.invalid",lambda r:{},max_tokens=budget)
        p=ExistingClientProvider("existing","model","https://example.invalid",lambda r:{})
        with self.assertRaises(ValueError):
            await p.complete([{"role":"user","content":"x"*65536}])
