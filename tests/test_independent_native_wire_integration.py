"""Exercise the real native contract through the offline wire codec.

All data is synthetic. No transport, credentials, persistence or model calls.
"""
import json
import unittest
from copy import deepcopy

from synora.claim_native_contract import FUNCTION_NAME, request_payload
from synora.independent_native_wire import MODEL, encode_request, parse_completed_response
from synora.native_transport_contract_review import inspect_result
from synora.store import Conflict


def frame(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")


def response(arguments):
    return {
        "choices": [{"finish_reason": "tool_calls", "message": {
            "content": None, "tool_calls": [{"id": "offline-fixture",
                "type": "function", "function": {
                    "name": FUNCTION_NAME, "arguments": json.dumps(arguments)}}]}}],
        "usage": {"prompt_tokens": 101, "completion_tokens": 37,
                  "total_tokens": 138, "prompt_tokens_details": {"cached_tokens": 20}},
    }


class WireIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.case = {"at": "2026-12-04T10:00:00+08:00",
                     "message": "以后示例报告默认使用公制单位。",
                     "claims": []}

    def test_real_schema_and_both_prompt_versions(self):
        for variant in ("v1", "scope-v2"):
            with self.subTest(variant=variant):
                original = request_payload(self.case, prompt_variant=variant)
                wire = json.loads(encode_request(frame(original), self.case,
                                                 prompt_variant=variant))
                self.assertEqual(wire, {**original, "model": MODEL, "stream": False,
                                        "thinking": {"type": "disabled"}})
                self.assertIs(wire["tools"][0]["function"]["strict"], True)
                self.assertEqual(wire["tool_choice"]["function"]["name"], FUNCTION_NAME)

    def test_changed_source_schema_and_budget_rejected(self):
        original = request_payload(self.case)
        for mutate in (
            lambda p: p["messages"][1].update(content="substituted"),
            lambda p: p["tools"][0]["function"].update(strict=False),
            lambda p: p.update(max_tokens=513),
            lambda p: p.update(model="substituted"),
        ):
            changed = deepcopy(original)
            mutate(changed)
            with self.assertRaises(Conflict):
                encode_request(frame(changed), self.case)

    def test_add_proposal_remains_unapplied_and_usage_preserved(self):
        args = {"edits": [{"op": "add", "claim": {
            "key": "report-units", "topic": "reports", "text": "示例报告默认使用公制单位。",
            "epistemic": "stated", "conditions": [], "from": self.case["at"],
            "until": ""}}], "nonpersistent": []}
        out = inspect_result(parse_completed_response(frame(response(args))), self.case, 7)
        self.assertEqual(out["status"], "preview")
        self.assertIs(out["applied"], False)
        self.assertEqual(out["semantic_quality"], "not_evaluated")
        self.assertEqual(out["proposal"]["edits"][0]["claim"]["conditions"], {})
        self.assertIsNone(out["proposal"]["edits"][0]["claim"]["until"])
        self.assertEqual(out["usage"]["total_tokens"], 138)
        self.assertEqual(out["usage"]["prompt_tokens_details"]["cached_tokens"], 20)
        self.assertEqual(self.case["claims"], [])

    def test_invalid_completed_response_is_not_no_change(self):
        for raw in (b'{"choices":[],"choices":[]}', b'{"x":1e400}', b'[]',
                    frame(response({"edits": [], "nonpersistent": ["invalid"]}))):
            out = inspect_result(parse_completed_response(raw), self.case, 7)
            self.assertIn(out["status"], ("invalid_envelope", "invalid_proposal"))
            self.assertIsNone(out["proposal"])
            self.assertIs(out["applied"], False)
        good = response({"edits": [], "nonpersistent": ["current_turn"]})
        out = inspect_result(parse_completed_response(frame(good)), self.case, 7)
        self.assertEqual(out["status"], "no_change")
        self.assertIs(out["applied"], False)
