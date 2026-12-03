import ast
import unittest
from synora.shared_host_integration import integrate,extend_envelope
from synora.decision_envelope import request_fields,BETA_URL

SOURCE="""def invoke(name,args):
    return api('https://api.deepseek.com/chat/completions', config['fixture'], 'POST', {'model':config['model'],'messages':[]})
if __name__ == '__main__':
    HTTPServer(('127.0.0.1',8000), Handler).serve_forever()
"""

class HostEnvelopeTests(unittest.TestCase):
    def baseline(self):
        return integrate(SOURCE,root="/fixture/socket",release="/fixture/old",grant="/fixture/grant")
    def functions(self,s):
        return {n.name:n for n in ast.walk(ast.parse(s)) if isinstance(n,ast.FunctionDef)}
    def test_separate_callback_fixed_endpoint_and_no_normal_change(self):
        old=self.baseline()
        for mode in ("synora_reply_v1:forced","synora_reply_v1:strict"):
            candidate=extend_envelope(old,release="/fixture/new",mode=mode)
            before,after=self.functions(old),self.functions(candidate)
            for k,v in before.items():self.assertEqual(ast.dump(v),ast.dump(after[k]))
            self.assertIn("_synora_sys.path.insert(0, '/fixture/new')",candidate)
            self.assertIn("envelope_mode="+repr(mode),candidate)
            calls=[]
            def api(url,credential,method,payload):
                calls.append((url,method,payload))
                return {"fixture":True}
            from types import SimpleNamespace
            env={"api":api,"config":{"fixture":None},"_synora_model":"deepseek-flash",
                 "_synora_fields":request_fields}
            for name in ("_synora_complete","_synora_envelope_complete"):
                exec(compile(ast.Module(body=[after[name]],type_ignores=[]),"<mock>","exec"),env)
            plain={"messages":[{"role":"user","content":"synthetic"}],"max_tokens":128,
                   "thinking":False,"temperature":0.1}
            env["_synora_complete"](plain)
            self.assertEqual(calls[-1][0],"https://api.deepseek.com/chat/completions")
            self.assertNotIn("tools",calls[-1][2])
            strict=mode.endswith(":strict")
            fixed={**plain,**request_fields(strict=strict)}
            env["_synora_envelope_complete"](fixed)
            self.assertEqual(calls[-1][0],BETA_URL if strict else "https://api.deepseek.com/chat/completions")
            self.assertEqual(calls[-1][2]["tools"],fixed["tools"])
            self.assertEqual(calls[-1][2]["tool_choice"],fixed["tool_choice"])
            for bad in ({**fixed,"tools":[]},{**fixed,"response_format":{"type":"json_object"}},{**fixed,"thinking":True}):
                with self.assertRaises(ValueError):env["_synora_envelope_complete"](bad)
            self.assertEqual(len(calls),2)
    def test_reject_unreviewed_source_and_duplicate_extension(self):
        old=self.baseline()
        for source in (SOURCE,old.replace("'stream': False","'stream': True"),old.replace("_synora_complete, '/fixture/grant'","_synora_complete, '/fixture/grant', peer=custom")):
            with self.assertRaises(ValueError):extend_envelope(source,release="/fixture/new",mode="synora_reply_v1:strict")
        new=extend_envelope(old,release="/fixture/new",mode="synora_reply_v1:strict")
        with self.assertRaises(ValueError):extend_envelope(new,release="/fixture/new",mode="synora_reply_v1:strict")
        with self.assertRaises(ValueError):extend_envelope(old,release="relative",mode="synora_reply_v1:strict")
