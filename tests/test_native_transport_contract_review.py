import json
import unittest
from copy import deepcopy
from synora.native_transport_contract_review import check_request,inspect_result
from synora.claim_native_contract import request_payload
from synora.claim_native_probe import fixture
from synora.store import Conflict
from test_claim_native_contract import response

def frame(x):
    return json.dumps(x,ensure_ascii=False,allow_nan=False).encode()

class NativeTransportReviewTests(unittest.TestCase):
    def setUp(self):
        self.case=fixture()
        self.p=request_payload(self.case)
    def test_exact_request_reconstructed(self):
        raw=frame(dict(reversed(list(self.p.items()))))
        out=check_request(raw,self.case)
        self.assertEqual(out,self.p)
        out["tools"].clear()
        self.assertEqual(check_request(raw,self.case),self.p)
    def test_reject_changed_request_fields(self):
        for key,value in (("max_tokens",513),("thinking",0),("temperature",True),
                          ("model","another"),("endpoint","https://example.invalid"),
                          ("tools",[]),("tool_choice","auto"),("structured",True)):
            with self.subTest(key=key):
                p=deepcopy(self.p);p[key]=value
                with self.assertRaises(Conflict):check_request(frame(p),self.case)
    def test_reject_prompt_and_observation_substitution(self):
        for i in (0,1):
            p=deepcopy(self.p);p["messages"][i]["content"]+="changed"
            with self.assertRaises(Conflict):check_request(frame(p),self.case)
        other=deepcopy(self.case);other["message"]="Different synthetic observation"
        with self.assertRaises(Conflict):check_request(frame(request_payload(other)),self.case)
    def test_reject_schema_and_scope_changes(self):
        p=deepcopy(self.p);p["tools"][0]["function"]["strict"]=1
        with self.assertRaises(Conflict):check_request(frame(p),self.case)
        p=deepcopy(self.p);data=json.loads(p["messages"][1]["content"])
        data["claims"][0]["conditions"]={"recipient":"audit"}
        p["messages"][1]["content"]=json.dumps(data,ensure_ascii=False)
        with self.assertRaises(Conflict):check_request(frame(p),self.case)
    def test_variant_bound(self):
        p=request_payload(self.case,prompt_variant="scope-v2")
        self.assertEqual(check_request(frame(p),self.case,prompt_variant="scope-v2"),p)
        with self.assertRaises(Conflict):check_request(frame(p),self.case)
    def test_invalid_json_bounds_and_duplicate_keys(self):
        for raw in (b"",b"x"*32769,b"\xff",b'{"a":NaN}',b'{"a":1,"a":2}',b'{"a":{"x":1,"x":2}}',b'['*2000+b']'*2000):
            with self.subTest(raw=raw[:24]):
                with self.assertRaises((ValueError,Conflict)):check_request(raw,self.case)
    def test_return_preserves_no_change_and_numeric_usage(self):
        r=response('{"edits":[],"nonpersistent":["current_turn"]}')
        r["usage"]["prompt_tokens_details"]={"cached_tokens":20,"other":"discard"}
        r["metadata"]="discard";r["choices"][0]["message"]["reasoning_content"]="discard"
        out=inspect_result(r,self.case,3)
        self.assertEqual(out,{"status":"no_change","proposal":{"edits":[],"nonpersistent":["current_turn"]},
            "usage":{"prompt_tokens":120,"completion_tokens":80,"total_tokens":200,"prompt_tokens_details":{"cached_tokens":20}},
            "applied":False,"semantic_quality":"not_evaluated"})
    def test_invalid_envelope_never_no_change(self):
        for raw in ({"choices":[]},response("{}"),response('{"edits":[],"nonpersistent":["invalid"]}')):
            out=inspect_result(raw,self.case,3)
            self.assertIn(out["status"],("invalid_envelope","invalid_proposal"))
            self.assertIsNone(out["proposal"]);self.assertIs(out["applied"],False)
    def test_valid_proposal_is_not_approval(self):
        c={k:deepcopy(self.case["claims"][0][k]) for k in ("key","topic","text","epistemic","conditions","from","until")}
        c.update(text="巡检表默认用电子版。",conditions=[],until="",**{"from":self.case["at"]})
        r=response(json.dumps({"edits":[{"op":"replace","record":"s1","claim":c}],"nonpersistent":[]},ensure_ascii=False))
        out=inspect_result(r,self.case,3)
        self.assertEqual(out["status"],"preview")
        self.assertEqual(out["proposal"]["edits"][0]["claim"]["text"],c["text"])
        self.assertIs(out["applied"],False)
        self.assertEqual(out["semantic_quality"],"not_evaluated")

if __name__=="__main__":unittest.main()
