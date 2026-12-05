import tempfile
import time
import unittest
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from rebuild.chat import Chat
from rebuild.mcp_host import BusinessAuth, build_http_app
from synora.runtime import Reply


class Model:
    name = "DeepSeek"
    model = "test"
    async def complete(self, messages):
        return Reply("test response", {})


class BusinessAuthTests(unittest.TestCase):
    def setUp(self):
        self.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.issuer = "https://test-team.cloudflareaccess.com"
        self.audience = "b" * 64
        self.origin = "https://mcp.example.test"
        keys = SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=self.private.public_key()))
        self.auth = BusinessAuth(self.issuer, self.audience, "owner@example.test",
                                 website_audience="a"*64, key_client=keys)

    def token(self, **changes):
        now = int(time.time())
        claims = {"iss": self.issuer, "aud": [self.audience], "sub": "owner-subject",
                  "email": "owner@example.test", "type": "app", "iat": now, "exp": now+120}
        return jwt.encode({**claims, **changes}, self.private, algorithm="RS256", headers={"kid": "test"})

    def test_independent_identity(self):
        self.assertEqual(self.auth({"HTTP_CF_ACCESS_JWT_ASSERTION": self.token()}), "owner-subject")
        for changes in ({"aud": ["a"*64]}, {"aud": [self.audience, "a"*64]},
                        {"email": "other@example.test"}, {"exp": int(time.time())-1}):
            self.assertIsNone(self.auth({"HTTP_CF_ACCESS_JWT_ASSERTION": self.token(**changes)}))
        self.assertIsNone(self.auth({"HTTP_AUTHORIZATION": "Bearer opaque"}))

    def test_http_sdk(self):
        try:
            import mcp
            from starlette.testclient import TestClient
        except ImportError:
            self.skipTest("optional MCP transport dependency not installed")
        with tempfile.TemporaryDirectory() as root:
            chat = Chat(root, [Model()])
            sid = chat.create("owner-subject")
            app = build_http_app(chat, None, self.auth, self.origin)
            with TestClient(app, base_url=self.origin) as client:
                def rpc(method, params, token=None, **extra):
                    headers = {"Accept": "application/json, text/event-stream",
                               "MCP-Protocol-Version": "2025-11-25"}
                    if token is not None:
                        headers["Cf-Access-Jwt-Assertion"] = token
                    headers.update(extra)
                    return client.post("/mcp", headers=headers,
                         json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
                token = self.token()
                self.assertEqual(rpc("tools/list", {}).status_code, 401)
                self.assertEqual(rpc("tools/list", {}, self.token(aud=["a"*64])).status_code, 401)
                self.assertEqual(rpc("tools/list", {}, token, Host="other.test").status_code, 403)
                self.assertEqual(client.get("/api/settings", headers={"Cf-Access-Jwt-Assertion": token}).status_code, 404)
                response = rpc("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                               "clientInfo": {"name": "test", "version": "1"}}, token)
                self.assertEqual(response.status_code, 200, response.text)
                response = rpc("tools/list", {}, token)
                self.assertEqual(response.status_code, 200, response.text)
                names = {t["name"] for t in response.json()["result"]["tools"]}
                self.assertEqual(names, {"synora_sessions", "synora_create", "synora_history",
                                         "synora_send", "synora_feedback", "synora_reflect"})
                response = rpc("tools/call", {"name": "synora_sessions", "arguments": {}}, token)
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()["result"]
                self.assertFalse(result.get("isError", False), result)
                self.assertIn(sid, str(result))
                self.assertEqual(response.headers["cache-control"], "no-store")
