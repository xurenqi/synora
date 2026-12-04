"""Isolated independent business audience tests with signed synthetic JWTs."""
import json
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread
try:
    from starlette.testclient import TestClient
    import jwt
    import mcp
except ImportError:
    raise unittest.SkipTest("optional MCP/Access dependencies not installed")
import test_access_identity as fixture
from synora.business_access import BusinessAccessIdentity, make_business_handler
from synora.business_mcp_http import build_http_app


class BusinessAudienceTests(unittest.TestCase):
    setUp = fixture.AccessTests.setUp
    token = fixture.AccessTests.token
    request = fixture.AccessTests.request

    def business(self, **changes):
        cfg = {"issuer": self.issuer, "audience": "b"*64,
               "members": {self.email: self.member,
                           "member@example.invalid": self.second}}
        cfg.update(changes)
        return BusinessAccessIdentity(self.access, cfg,
            authorize=lambda identity: identity["id"] in self.allowed,
            key_client=self.access.keys)

    def start_business(self):
        self.allowed = {self.member, self.second}
        self.business_origin = "https://mcp.example.invalid"
        self.business_access = self.business()
        handler = make_business_handler(self.business_access,
            public_origin=self.business_origin, website_origin=self.origin, port=0)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.shutdown)
        self.business_port = server.server_address[1]

    def business_request(self, path, token, method="GET", body=None):
        c = HTTPConnection("127.0.0.1", self.business_port, timeout=5)
        headers = {"Host":"mcp.example.invalid", "Origin":self.business_origin,
                   "Cf-Access-Jwt-Assertion": token}
        if body is not None:
            headers["Content-Type"] = "application/json"
        try:
            c.request(method, path, json.dumps(body) if body is not None else None, headers)
            r = c.getresponse()
            return r.status, json.loads(r.read())
        finally:
            c.close()

    def test_separate_audience_and_mapping(self):
        self.start_business()
        with self.assertRaises(ValueError):
            self.business(audience=self.audience)
        with self.assertRaises(ValueError):
            self.business(members={self.email:self.second})
        with self.assertRaises(ValueError):
            self.business(issuer="https://other.cloudflareaccess.com")
        with self.assertRaises(ValueError):
            make_business_handler(self.business_access, public_origin=self.origin,
                                  website_origin=self.origin, port=0)
        good = self.token(aud=["b"*64])
        self.assertEqual(self.request("/api/me", good)[0], 401)
        self.assertEqual(self.business_request("/api/me", self.token())[0], 401)
        self.assertEqual(self.business_request("/api/me",
            self.token(aud=["b"*64,self.audience]))[0], 401)
        status, data = self.business_request("/api/me", good)
        self.assertEqual((status, data["id"]), (200,self.member))
        self.assertNotIn("model_settings",data)
        for path, method in (("/", "GET"), ("/api/settings/models","GET"),
            ("/api/settings/models","POST"), ("/api/profile","POST"),
            ("/api/room/create","POST"), ("/api/cognition/autonomy","POST"),
            ("/api/release","POST")):
            self.assertEqual(self.business_request(path,good,method,
                {} if method=="POST" else None)[0],404)
        self.allowed.remove(self.member)
        self.assertEqual(self.business_request("/api/me",good)[0],401)
        self.assertEqual(self.request("/api/me",self.token())[0],200)

    def test_mcp_uses_independent_business_api_and_revocation(self):
        self.start_business()
        app = build_http_app(self.business_access,
            public_origin=self.business_origin, api_port=self.business_port)
        owner = self.token(aud=["b"*64])
        other = self.token(aud=["b"*64],email="member@example.invalid")
        with TestClient(app,base_url=self.business_origin) as client:
            def rpc(token, name, arguments):
                return client.post("/mcp",headers={
                    "Accept":"application/json, text/event-stream",
                    "MCP-Protocol-Version":"2025-11-25",
                    "Cf-Access-Jwt-Assertion":token},json={
                    "jsonrpc":"2.0","id":1,"method":"tools/call",
                    "params":{"name":name,"arguments":arguments}})
            r = rpc(owner,"synora_status",{})
            self.assertEqual(r.status_code,200,r.text)
            result=r.json()["result"]
            self.assertFalse(result.get("isError",False), result)
            data=result.get("structuredContent")
            if data is None:
                data=json.loads(result["content"][0]["text"])
            self.assertEqual(data["id"],self.member)
            self.assertTrue(rpc(other,"synora_history",
                {"room":self.room}).json()["result"]["isError"])
            self.assertEqual(rpc(self.token(),"synora_status",{}).status_code,401)
            self.allowed.remove(self.member)
            self.assertEqual(rpc(owner,"synora_status",{}).status_code,401)
            self.assertEqual(self.request("/api/me",self.token())[0],200)
