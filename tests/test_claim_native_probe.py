import ast
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from synora.claim_native_probe import fixture,run_once,prepare_host
from synora.claim_native_contract import request_payload,FUNCTION_NAME

HOST="""import os
def api(url, key, method, payload):
    raise AssertionError("mock host must not send")
if __name__ == '__main__':
    try:
        _synora_model = os.environ['MODEL']
        def _synora_envelope_complete(request):
            return api('https://api.deepseek.com/beta/chat/completions', os.environ['KEY'], 'POST', payload)
        _synora_gateway = start()
    except Exception:
        pass
    http.serve_forever()
"""
def valid_response():
    return {"choices":[{"finish_reason":"tool_calls","message":{"content":None,
        "tool_calls":[{"type":"function","id":"test","function":{"name":FUNCTION_NAME,
        "arguments":json.dumps({"edits":[],"nonpersistent":["current_turn"]})}}]}}],
        "usage":{"prompt_tokens":100,"completion_tokens":10,"total_tokens":110}}
class NativeProbeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
    def run_probe(self,complete):
        return run_once(self.root,"/run/test-permit",complete,model="deepseek-flash")
    def read(self,name):
        return json.loads((self.root/name).read_text())
    @patch("synora.claim_native_probe.grant_active",return_value=True)
    def test_exact_single_request_and_no_replay(self,g):
        calls=[]
        def complete(payload):
            self.assertTrue((self.root/"started.json").is_file())
            calls.append(payload)
            return valid_response()
        self.assertEqual(self.run_probe(complete),"provider_returned")
        self.assertEqual(calls,[request_payload(fixture())])
        self.assertEqual(self.read("result.json")["preview"]["status"],"no_change")
        self.assertFalse(self.read("result.json")["production_write"])
        with self.assertRaises(FileExistsError):self.run_probe(complete)
        self.assertEqual(len(calls),1)
    @patch("synora.claim_native_probe.grant_active",return_value=False)
    def test_denied_never_calls(self,g):
        with self.assertRaises(PermissionError):self.run_probe(lambda p:self.fail())
        self.assertFalse((self.root/"started.json").exists())
    @patch("synora.claim_native_probe.grant_active",side_effect=[True,False])
    def test_revoked_after_admission(self,g):
        self.assertEqual(self.run_probe(lambda p:self.fail()),"revoked_before_call")
        self.assertEqual(self.read("result.json")["status"],"revoked_before_call")
    @patch("synora.claim_native_probe.grant_active",return_value=True)
    def test_uncertain_receipt_no_resend(self,g):
        (self.root/"started.json").write_text("{}")
        with self.assertRaises(FileExistsError):self.run_probe(lambda p:self.fail())
    @patch("synora.claim_native_probe.grant_active",return_value=True)
    def test_http_error_is_sanitized(self,g):
        def call(p):raise HTTPError("https://example.invalid/hidden",400,"private error",{},None)
        self.assertEqual(self.run_probe(call),"http_error")
        r=self.read("result.json");self.assertEqual(r["http_status"],400)
        self.assertNotIn("private error",str(r));self.assertNotIn("example.invalid",str(r))
    @patch("synora.claim_native_probe.grant_active",return_value=True)
    def test_exception_uncertain_not_retried(self,g):
        def call(p):raise TimeoutError("private diagnostic")
        self.assertEqual(self.run_probe(call),"transport_or_decode_uncertain")
        self.assertNotIn("private diagnostic",str(self.read("result.json")))
        with self.assertRaises(FileExistsError):self.run_probe(lambda p:self.fail())
    def test_host_copy_only_fixed_main(self):
        h=hashlib.sha256(HOST.encode()).hexdigest()
        src=prepare_host(HOST,release="/tmp/release",root="/tmp/result",grant="/run/test-permit",expected_sha=h)
        tree=ast.parse(src)
        self.assertEqual(ast.dump(tree.body[1]),ast.dump(ast.parse(HOST).body[1]))
        main=tree.body[-1]
        self.assertNotIn("serve_forever",ast.unparse(main))
        self.assertNotIn("_synora_gateway",ast.unparse(main))
        self.assertIn("synora.claim_native_probe",src)
        with self.assertRaises(ValueError):prepare_host(HOST+"\n",release="/tmp/release",root="/tmp/result",grant="/run/test-permit",expected_sha=h)
