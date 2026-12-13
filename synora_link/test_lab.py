"""Use synthetic signed assertions and an in-memory lab, never a provider."""
import json
import time
import unittest
from unittest.mock import patch

import httpx
import jwt
from starlette.testclient import TestClient

from rebuild.link_lab import ScopedAuth, scoped
from synora_link import test_mcp_host as base
from synora_link.lab import Lab, NAMES
from synora_link.mcp_host import ORIGIN, build_http_app

MAIL = {"link_send", "link_read", "link_status"}
TRIAL = {"provider": "Qwen", "messages": [{"role": "user", "content": "synthetic"}]}


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.h = h = base.MCPTests()
        self.addCleanup(h.doCleanups)
        h.setUp()
        self.secret = b"s"*32
        self.auth = ScopedAuth(h.issuer, "b"*64, "test@example.invalid",
                               website_audience="c"*64, link_audience=h.aud,
                               secret=lambda: self.secret, key_client=h.gate.keys)
        self.calls = []
        self.lab = Lab(httpx.MockTransport(self.exchange), lambda: b"s"*32)
        self.client = TestClient(build_http_app(h.mail, h.creds, h.gate, lab=self.lab), base_url=ORIGIN)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def exchange(self, request):
        self.assertEqual(str(request.url), "http://127.0.0.1:18769/lab/mcp")
        self.assertNotIn("authorization", request.headers)
        body = json.loads(request.content)
        token = request.headers["cf-access-jwt-assertion"]
        proof = request.headers["x-link-proof"].encode()
        if not self.check(token, proof):
            return httpx.Response(401)
        if body["method"] == "tools/list":
            result = {"tools": [{"name": n} for n in NAMES | {"synora_send"}]}
        else:
            self.calls.append(body["params"])
            result = {"structuredContent": {"ok": True}}
        return httpx.Response(200, json={"result": result})

    def check(self, token, proof, path="/lab/mcp"):
        import asyncio
        async def app(scope, receive, send):
            return self.auth({"HTTP_CF_ACCESS_JWT_ASSERTION": token})
        return asyncio.run(scoped(app)({"type": "http", "path": path, "method": "POST",
                            "headers": [(b"x-link-proof", proof)]}, None, None))

    def names(self):
        return {x["name"] for x in self.h.rpc(self.client, "tools/list").json()["result"]["tools"]}

    def call(self, name, args):
        return self.h.tool(self.client, name, args)

    def test_all_tools(self):
        self.assertEqual(self.names(), MAIL | NAMES)
        for name, args in [("list_models", {}), ("run_inference", {"trial": TRIAL}),
                           ("run_experiment", {"trials": [TRIAL]*32}),
                           ("get_experiment", {"experiment_id": "a"*32}),
                           ("cancel_experiment", {"experiment_id": "a"*32})]:
            self.assertTrue(self.h.output(self.call(name, args))["ok"])
            self.assertEqual(self.calls[-1], {"name": name, "arguments": args})

    def test_schema(self):
        items = self.h.rpc(self.client, "tools/list").json()["result"]["tools"]
        tool = next(t for t in items if t["name"] == "run_experiment")
        schema = tool["inputSchema"]["properties"]["trials"]
        self.assertEqual((schema["minItems"], schema["maxItems"]), (1, 32))

    def test_owner_and_route(self):
        import hmac
        def proof(token, offset=0):
            stamp = str(int(time.time()) + offset)
            return (stamp+"."+hmac.new(self.secret,(stamp+"."+token).encode(),"sha256").hexdigest()).encode()
        token = self.h.headers()["Cf-Access-Jwt-Assertion"]
        self.assertFalse(self.check(token, proof(token), "/mcp"))
        self.assertFalse(self.check(token, proof(token, -90)))
        self.assertFalse(self.check(token, b""))
        self.assertTrue(self.check(self.h.headers("b"*64)["Cf-Access-Jwt-Assertion"], b"", "/mcp"))
        data = jwt.decode(token, options={"verify_signature": False})
        for update in ({"email":"other@example.invalid"}, {"aud":["a"*64, "b"*64]}):
            other = jwt.encode({**data, **update}, self.h.key, algorithm="RS256", headers={"kid":"test"})
            self.assertFalse(self.check(other, proof(other)))

    def test_fails_closed(self):
        self.secret = b"x"*32
        self.assertEqual(self.names(), MAIL)
        self.assertTrue(self.call("run_inference", {"trial": TRIAL})["isError"])
        self.assertEqual(self.calls, [])
        receipt = self.h.output(self.call("link_send", {"conversation":"thread-001",
                                "request_key":"request-001","body":"synthetic"}))
        self.assertEqual(receipt["state"], "queued")
        self.h.creds.revoke("mio")
        self.assertEqual(self.h.rpc(self.client,"tools/list").status_code,403)

    def test_invalid_input(self):
        for args in ([], [TRIAL]*33, [{**TRIAL, "endpoint": "invalid"}], [{**TRIAL,"max_tokens":4097}]):
            self.assertTrue(self.call("run_experiment", {"trials":args})["isError"])
        with self.assertRaises(ValueError):
            self.lab.rpc("unused", "synora_send", {})
        self.assertEqual(self.calls, [])

    def test_no_retry_or_exception_disclosure(self):
        with patch.object(self.lab, "rpc", side_effect=TimeoutError("private detail")) as rpc:
            result = self.call("run_inference", {"trial":TRIAL})
            self.assertTrue(result["isError"])
            self.assertNotIn("private detail", str(result))
            self.assertEqual(rpc.call_count, 1)
            self.assertEqual(self.names(), MAIL)
