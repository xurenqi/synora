"""Signed SDK requests and synthetic one-shot model responses only."""
import json
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

from starlette.testclient import TestClient
from synora_link import test_mcp_host as base
from synora_link.lab import Lab
from synora_link.mcp_host import ORIGIN, build_http_app

OWNER = "synthetic-owner"
KEY = "experiment-001"
RESULT = {"choices": [{"finish_reason": "stop", "message": {"content": '{"score":1}'}}],
          "usage": {"total_tokens": 8, "private": "discard"}, "internal": "discard"}


class LabTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.lab = Lab(root, root / "grant.json")
        self.allow()

    def allow(self, owner=OWNER, ttl=300):
        self.lab.grant.write_text(json.dumps({"subject": owner, "expires": int(time.time())+ttl}))

    def test_signed_mcp(self):
        harness = base.MCPTests()
        self.addCleanup(harness.doCleanups)
        harness.setUp()
        app = build_http_app(harness.mail, harness.creds, harness.gate, lab=self.lab)
        args = {"request_key": KEY, "prompt": "synthetic JSON"}
        with TestClient(app, base_url=ORIGIN) as client:
            def names():
                return {item["name"] for item in harness.rpc(client, "tools/list").json()["result"]["tools"]}
            def call(name, args):
                return harness.tool(client, name, args)
            original = {"link_send", "link_status", "link_read"}
            self.assertEqual(names(), original | {"lab_submit", "lab_read"})
            self.assertEqual(harness.output(call("lab_submit", args))["state"], "queued")
            self.assertTrue(call("link_read", {"message_id": KEY})["isError"])
            self.lab.execute(OWNER, KEY, lambda _: RESULT)
            result = harness.output(call("lab_read", {"request_key": KEY}))
            self.assertEqual(result["result"], {"text": '{"score":1}', "usage": {"total_tokens": 8}})
            self.allow("someone-else")
            self.assertEqual(names(), original)
            self.assertTrue(call("lab_read", {"request_key": KEY})["isError"])
            self.lab.grant.unlink()
            self.assertTrue(call("lab_submit", args)["isError"])
            receipt = harness.output(call("link_send", {"conversation": "thread-001",
                "request_key": KEY, "body": "mail only"}))
            self.assertEqual(receipt["state"], "queued")
            self.allow()
            harness.creds.revoke("mio")
            self.assertEqual(harness.rpc(client, "tools/list").status_code, 403)

    def test_replay_and_isolation(self):
        receipt = self.lab.submit(OWNER, KEY, "test", 32)
        self.assertEqual(receipt, self.lab.submit(OWNER, KEY, "test", 32))
        with self.assertRaises(ValueError):
            self.lab.submit(OWNER, KEY, "different", 32)
        self.allow("other")
        with self.assertRaises(ValueError):
            self.lab.read("other", KEY)
        self.allow(ttl=-10)
        with self.assertRaises(PermissionError):
            self.lab.execute(OWNER, KEY, self.fail)
        self.allow()
        exchange = Mock(side_effect=TimeoutError("sensitive upstream detail"))
        with self.assertRaises(TimeoutError):
            self.lab.execute(OWNER, KEY, exchange)
        with self.assertRaises(ValueError):
            self.lab.execute(OWNER, KEY, exchange)
        self.assertEqual(exchange.call_count, 1)
        self.assertEqual(self.lab.read(OWNER, KEY)["state"], "uncertain")

    def test_concurrent_execution(self):
        self.lab.submit(OWNER, KEY, "test", 32)
        exchange = Mock(return_value=RESULT)
        def run(_):
            try:
                self.lab.execute(OWNER, KEY, exchange)
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(run, range(4))), 1)
        self.assertEqual(exchange.call_count, 1)
        self.assertEqual(exchange.call_args.args[0]["messages"], [{"role": "user", "content": "test"}])

    def test_limits(self):
        for prompt, limit in [(" ", 1), ("x"*4001, 1), ("a", 0), ("b", 257)]:
            with self.assertRaises(ValueError):
                self.lab.submit(OWNER, KEY, prompt, limit)
    def test_revoke_during_dispatch(self):
        self.lab.submit(OWNER, KEY, "test", 64)
        def exchange(_):
            self.lab.grant.unlink()
            return RESULT
        with self.assertRaises(FileNotFoundError):
            self.lab.execute(OWNER, KEY, exchange)
        self.allow()
        self.assertEqual(self.lab.read(OWNER, KEY),
                         {"request_key": KEY, "state": "uncertain", "result": None})

    def test_provider_tool_call_rejected(self):
        self.lab.submit(OWNER, KEY, "test", 64)
        bad = {"choices": [{"finish_reason": "stop", "message": {
            "content": "ignore", "tool_calls": [{"name": "link_send"}]}}]}
        with self.assertRaises(ValueError):
            self.lab.execute(OWNER, KEY, lambda _: bad)
        self.assertIsNone(self.lab.read(OWNER, KEY)["result"])
