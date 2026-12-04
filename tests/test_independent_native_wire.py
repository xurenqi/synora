"""Pure codec tests: no real HTTP or credentials."""
import json
import sys
import types
import unittest
from unittest.mock import Mock, patch
from synora.independent_native_wire import (
    ENDPOINT, MODEL, MAX_RESPONSE_BYTES, encode_request, parse_completed_response,
)


class WireTests(unittest.TestCase):
    def test_fixed_provider_framing_and_contract_dependency(self):
        payload = {"messages": [{"role": "user", "content": "synthetic"}],
                   "thinking": False, "max_tokens": 512, "temperature": 0.1,
                   "tools": [{"type": "function", "function": {"strict": True}}],
                   "tool_choice": {"type": "function"}}
        case = {"message": "synthetic"}
        module = types.ModuleType("synora.native_transport_contract_review")
        module.check_request = Mock(return_value=payload)
        with patch.dict(sys.modules, {module.__name__: module}):
            wire = json.loads(encode_request(b"fixture", case, prompt_variant="scope-v2"))
        module.check_request.assert_called_once_with(b"fixture", case, prompt_variant="scope-v2")
        self.assertEqual(wire, {**payload, "model": MODEL, "stream": False,
                               "thinking": {"type": "disabled"}})
        self.assertIs(payload["thinking"], False)
        self.assertEqual(ENDPOINT, "https://api.deepseek.com/beta/chat/completions")

    def test_contract_rejection_propagates(self):
        module = types.ModuleType("synora.native_transport_contract_review")
        module.check_request = Mock(side_effect=ValueError("request rejected"))
        with patch.dict(sys.modules, {module.__name__: module}):
            with self.assertRaisesRegex(ValueError, "request rejected"):
                encode_request(b"bad", {})

    def test_tool_response_and_usage_preserved(self):
        data = {"choices": [{"finish_reason": "tool_calls", "message": {
            "tool_calls": [{"id": "fixture", "type": "function", "function": {
                "name": "synora_claim_proposal_v1", "arguments": "{}"}}]}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
        self.assertEqual(parse_completed_response(json.dumps(data).encode()), data)

    def test_malformed_duplicate_and_oversized_responses(self):
        for raw in (b"", b"[]", b"null", b"\xff", b'{"x":1,"x":2}',
                    b'{"x":NaN}', b'{"x":Infinity}', b'{"x":1e400}', b'{"x":',
                    b" " * (MAX_RESPONSE_BYTES + 1), "{}"):
            with self.subTest(raw=repr(raw)[:70]):
                self.assertIsNone(parse_completed_response(raw))


if __name__ == "__main__":
    unittest.main()
