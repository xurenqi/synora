import json
import unittest
from copy import deepcopy
from evals.claim_scope_pilot import plan
from synora.claim_native_contract import FUNCTION_NAME,request_fields,request_payload,decode_result,decode_arguments,PROMPT_NATIVE
from synora.claim_proposal_v5 import preview
from synora.store import encode,Conflict

def to_wire(value):
    out=deepcopy(value)
    for op in out["edits"]:
        if "claim" in op:
            c=op["claim"]
            c["conditions"]=[{"key":k,"value":v} for k,v in c["conditions"].items()]
            if c["until"] is None:c["until"]=""
    return out

def response(raw):
    return {"choices":[{"finish_reason":"tool_calls","message":{"content":None,
      "tool_calls":[{"type":"function","id":"fixture-call","function":{
          "name":FUNCTION_NAME,"arguments":raw}}]}}],
      "usage":{"prompt_tokens":120,"completion_tokens":80,"total_tokens":200,"secret":"ignored"}}

class NativeClaimTests(unittest.TestCase):
    def setUp(self):
        self.case=plan()["cases"][0]
        self.claim={k:deepcopy(self.case["claims"][0][k]) for k in ("key","topic","text","epistemic","conditions","from","until")}
        self.claim.update(text="先概述，再按需展开。",**{"from":self.case["at"]})
        self.value={"edits":[{"op":"replace","record":"s1","claim":self.claim}],
                    "nonpersistent":["current_turn","redundant"]}
    def test_fixed_schema_objects_closed_and_required(self):
        fields=request_fields()
        self.assertEqual(fields["tool_choice"]["function"]["name"],FUNCTION_NAME)
        fn=fields["tools"][0]["function"];self.assertIs(fn["strict"],True)
        def walk(s):
            if "anyOf" in s:
                self.assertEqual(set(s),{"anyOf"})
                for a in s["anyOf"]:walk(a)
            elif s["type"]=="object":
                self.assertIs(s["additionalProperties"],False)
                self.assertEqual(set(s["required"]),set(s["properties"]))
                for a in s["properties"].values():walk(a)
            elif s["type"]=="array":walk(s["items"])
            else:self.assertEqual(s["type"],"string")
        walk(fn["parameters"])
        fields["tools"].clear()
        self.assertEqual(len(request_fields()["tools"]),1)
    def test_request_only_synthetic_input_and_fixed_budget(self):
        p=request_payload(self.case)
        self.assertEqual(p["max_tokens"],512);self.assertIs(p["thinking"],False)
        self.assertEqual(p["messages"][0]["content"],PROMPT_NATIVE)
        self.assertIn("conditions is a list",PROMPT_NATIVE)
        self.assertNotIn("until=null allowed",PROMPT_NATIVE)
        self.assertEqual(set(json.loads(p["messages"][1]["content"])),{"at","observation","claims"})
        bad=deepcopy(self.case);bad["message"]="x"*33000
        with self.assertRaises(ValueError):request_payload(bad)
    def test_lossless_replacement_matches_v5(self):
        expected=preview(encode(self.value),self.case,3)
        actual=decode_result(response(encode(to_wire(self.value))),self.case,3)
        self.assertEqual((actual["status"],actual["after"],actual["proposal"]),expected)
        self.assertFalse(actual["applied"]);self.assertEqual(actual["semantic_quality"],"unknown")
        self.assertEqual(actual["usage"],{"prompt_tokens":120,"completion_tokens":80,"total_tokens":200})
    def test_nested_condition_and_known_expiry(self):
        case=plan()["cases"][2]
        claim={**self.claim,"key":"units","topic":"drawings","text":"出口装配图采用毫米",
               "conditions":{"project":"export","drawing":"assembly"},"until":"2026-12-20T10:00:00+08:00"}
        value={"edits":[{"op":"add","claim":claim}],"nonpersistent":["current_turn"]}
        a=decode_arguments(encode(to_wire(value)),case,5)
        self.assertEqual((a["status"],a["after"],a["proposal"]),preview(encode(value),case,5))
    def test_explicit_empty_and_malformed_not_no_change(self):
        a=decode_result(response('{"edits":[],"nonpersistent":["current_turn"]}'),self.case,3)
        self.assertEqual(a["status"],"no_change")
        for raw in ('{"no_change":true}','{"edits":[],"edits":[],"nonpersistent":[]}',
                    '{"edits":[],"nonpersistent":["durable"]}','{}'):
            a=decode_result(response(raw),self.case,3)
            self.assertEqual(a["status"],"invalid_proposal")
            self.assertEqual(a["after"],self.case["claims"])
    def test_duplicate_conditions_and_wrong_wire_types(self):
        for pairs in ({},[{"key":"x","value":80}],[{"key":"x","value":"a"},{"key":"x","value":"a"}],
                     [{"key":"x","value":"a"},{"key":"x","value":"b"}],[{"key":"x","value":"80_percent"}]):
            v=to_wire(self.value);v["edits"][0]["claim"]["conditions"]=pairs
            self.assertEqual(decode_result(response(encode(v)),self.case,3)["status"],"invalid_proposal")
        v=to_wire(self.value);v["edits"][0]["claim"]["until"]=None
        self.assertEqual(decode_result(response(encode(v)),self.case,3)["status"],"invalid_proposal")
    def test_local_state_checks_remain_strict(self):
        for changes in ({"record":"missing"},{"claim":{**self.claim,"conditions":[{"key":"project","value":"other"}],"until":""}}):
            v=to_wire(self.value);v["edits"][0].update(changes)
            self.assertEqual(decode_result(response(encode(v)),self.case,3)["status"],"invalid_proposal")
        v=to_wire(self.value);v["edits"]*=5
        self.assertEqual(decode_result(response(encode(v)),self.case,3)["status"],"invalid_proposal")
    def test_no_dispatch_prose_truncation_or_mixed_call(self):
        r=response(encode(to_wire(self.value)))
        for variant in ("wrong_name","multiple","mixed","truncated","missing","deprecated"):
            x=deepcopy(r);c=x["choices"][0];m=c["message"]
            if variant=="wrong_name":m["tool_calls"][0]["function"]["name"]="delete"
            if variant=="multiple":m["tool_calls"]*=2
            if variant=="mixed":m["content"]="保存"
            if variant=="truncated":c["finish_reason"]="length"
            if variant=="missing":m["tool_calls"]=[]
            if variant=="deprecated":m["function_call"]={"name":"delete"}
            y=decode_result(x,self.case,3)
            self.assertEqual(y["status"],"invalid_envelope")
            self.assertEqual(y["after"],self.case["claims"])
    def test_injected_mock_transport_one_request_no_followup(self):
        calls=[]
        def transport(p):
            calls.append(deepcopy(p))
            return response(encode(to_wire(self.value)))
        a=decode_result(transport(request_payload(self.case)),self.case,3)
        self.assertEqual(len(calls),1)
        self.assertEqual(a["status"],"preview")
        self.assertFalse(a["applied"])
