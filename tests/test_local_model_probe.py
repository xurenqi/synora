import json
import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from synora.local_model_probe import start_once, call_once, validate_request, clean_response
from synora.local_probe_integration import integrate

UNIT="synora-model-probe-deadbeef.service"
REQUEST={"messages":[{"role":"user","content":"synthetic JSON"}],"max_tokens":256,
         "thinking":False,"temperature":0.1,"response_format":{"type":"json_object"}}
RESPONSE={"choices":[{"finish_reason":"stop","message":{"content":"{\"no_change\":true}"}}],
          "usage":{"prompt_tokens":1,"completion_tokens":2,"total_tokens":3},"extra":"discard"}

class LocalProbeTests(unittest.TestCase):
    def test_one_call_and_consumed_marker(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"enable").touch(mode=0o600)
            calls=[]
            def complete(req):
                calls.append(req)
                return RESPONSE
            # Unit-level fake peer authorization; production uses Linux SO_PEERCRED.
            with patch("synora.local_model_probe.peer_allowed",return_value=True):
                t=start_once(root,UNIT,complete,lifetime=4)
                self.assertEqual(call_once(root/"provider.sock",REQUEST),clean_response(RESPONSE))
                t.join(3)
            self.assertFalse(t.is_alive())
            self.assertEqual(calls,[REQUEST])
            self.assertFalse((root/"provider.sock").exists())
            self.assertFalse((root/"enable").exists())
            with self.assertRaises(FileNotFoundError):
                start_once(root,UNIT,complete)
    def test_unauthorized_peer_does_not_call(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"enable").touch(mode=0o600)
            calls=[]
            t=start_once(root,UNIT,lambda r:calls.append(r),lifetime=1)
            with self.assertRaises((OSError,ValueError)):
                call_once(root/"provider.sock",REQUEST)
            t.join(3)
            self.assertEqual(calls,[])
    def test_budget_and_strict_shape(self):
        for bad in ({**REQUEST,"max_tokens":257},{**REQUEST,"tools":[]},{**REQUEST,"thinking":True}):
            with self.assertRaises(ValueError):validate_request(bad)
        with self.assertRaises(ValueError):
            clean_response({"choices":[{"finish_reason":"length","message":{"content":"partial"}}]})
    def test_source_hook_preserves_original_http_dispatch(self):
        source="""def invoke(name,args):
    return api('https://api.deepseek.com/chat/completions', config['placeholder'], 'POST', {'model':config['model'],'messages':[]})
if __name__ == '__main__':
    HTTPServer(('127.0.0.1',8000), Handler).serve_forever()
"""
        result=integrate(source,root="/synthetic/probe",module_path="/synthetic/probe.py",unit=UNIT)
        self.assertIn(source.split("if __name__")[0],result)
        self.assertTrue(result.endswith("    HTTPServer(('127.0.0.1',8000), Handler).serve_forever()\n"))
        self.assertIn("# SYNORA_LOCAL_PROBE_V1",result)
        with self.assertRaises(ValueError):
            integrate(result,root="/synthetic/probe",module_path="/synthetic/probe.py",unit=UNIT)
