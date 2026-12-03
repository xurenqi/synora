import copy
import json
import unittest
from synora.qwen_gateway import client

META={"review":{"configured":True,"model":"qwen3.7-flash","protocol":"openai_chat","base_url":"https://dashscope.aliyuncs.com/compatible-mode/v1"}}
def result(body,finish="stop",calls=None):
    return {"choices":[{"finish_reason":finish,"message":{"content":body,"tool_calls":calls or []}}],
            "usage":{"prompt_tokens":100,"completion_tokens":12,"total_tokens":112,"prompt_tokens_details":{"cached_tokens":20}}}
class QwenGatewayTests(unittest.TestCase):
    def setUp(self):
        self.seen=[]
        self.payload={"thinking":False,"max_tokens":128,"temperature":0.1,
                      "messages":[{"role":"user","content":"Synthetic question"}]}
        self.output=result(json.dumps({"reply":"Synthetic answer"}))
        def response(role,payload):
            self.seen.append((role,copy.deepcopy(payload)))
            return copy.deepcopy(self.output)
        self.call=client(lambda:META,response)
    def test_plain_text_uses_json_non_thinking_and_unwraps(self):
        original=copy.deepcopy(self.payload)
        out=self.call(self.payload)
        self.assertEqual(self.payload,original)
        self.assertEqual(len(self.seen),1)
        sent=self.seen[0][1]
        self.assertEqual(sent["response_format"],{"type":"json_object"})
        self.assertIs(sent["thinking"],False)
        self.assertEqual(sent["max_tokens"],128)
        self.assertEqual(sent["messages"][1:],original["messages"])
        self.assertEqual(out["choices"][0]["message"]["content"],"Synthetic answer")
        self.assertEqual(out["usage"],self.output["usage"])
    def test_structured_response_not_rewrapped(self):
        self.payload["response_format"]={"type":"json_object"}
        self.output=result('{"state":3}')
        out=self.call(self.payload)
        self.assertEqual(self.seen[0][1],self.payload)
        self.assertEqual(out["choices"][0]["message"]["content"],'{"state":3}')
    def test_reject_bad_output_without_retry(self):
        for body in ['not JSON','{"reply":"a","reply":"b"}','{"reply":1}','{"reply":"a","extra":true}','{"reply":" "}']:
            self.output=result(body)
            before=len(self.seen)
            with self.assertRaises(ValueError):self.call(self.payload)
            self.assertEqual(len(self.seen),before+1)
        self.output=result('{"reply":"a"}',finish="length")
        with self.assertRaises(ValueError):self.call(self.payload)
    def test_non_thinking_explicit_and_usage_not_clamped(self):
        self.payload["thinking"]=True
        with self.assertRaises(ValueError):self.call(self.payload)
        self.assertEqual(self.seen,[])
        self.payload["thinking"]=False
        self.output["usage"]["completion_tokens"]=1400
        self.output["usage"]["total_tokens"]=1500
        self.assertEqual(self.call(self.payload)["usage"]["completion_tokens"],1400)
