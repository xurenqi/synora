"""Real signed synthetic Access JWTs; no external identity service or model."""
import json
import time
import unittest
try:
    import mcp
    from starlette.testclient import TestClient
    import jwt
except ImportError:
    raise unittest.SkipTest("optional MCP/Access dependencies not installed")
import test_access_identity as access_fixture
from synora.business_mcp_http import build_http_app


class BusinessHTTPTests(unittest.TestCase):
    setUp = access_fixture.AccessTests.setUp
    token = access_fixture.AccessTests.token

    def client(self):
        app=build_http_app(self.access,public_origin=self.origin,
                           api_port=self.server.server_address[1])
        return TestClient(app,base_url=self.origin)

    def rpc(self,client,method,params,token=None,extra=None):
        headers={"Accept":"application/json, text/event-stream",
                 "MCP-Protocol-Version":"2025-11-25"}
        if token is not None:
            headers["Cf-Access-Jwt-Assertion"]=token
        headers.update(extra or {})
        return client.post("/mcp",headers=headers,json={
            "jsonrpc":"2.0","id":1,"method":method,"params":params})

    def call(self,c,name,args,token):
        r=self.rpc(c,"tools/call",{"name":name,"arguments":args},token)
        self.assertEqual(r.status_code,200,r.text)
        result=r.json()["result"]
        self.assertEqual(r.headers["cache-control"],"no-store")
        return result

    def test_signed_identity_bound_per_call(self):
        with self.client() as c:
            owner=self.token()
            other=self.token(email="member@example.invalid")
            r=self.rpc(c,"initialize",{"protocolVersion":"2025-11-25",
                "capabilities":{},"clientInfo":{"name":"isolated-test","version":"1"}},owner)
            self.assertEqual(r.status_code,200,r.text)
            self.assertNotIn("mcp-session-id",r.headers)
            for token,expected in ((owner,self.member),(other,self.second),(owner,self.member)):
                result=self.call(c,"synora_status",{},token)
                self.assertFalse(result.get("isError",False),result)
                data=result.get("structuredContent")
                if data is None:
                    self.assertEqual(len(result["content"]),1)
                    self.assertEqual(result["content"][0]["type"],"text")
                    data=json.loads(result["content"][0]["text"])
                self.assertEqual(data["id"],expected)
            self.assertFalse(self.call(c,"synora_history",{"room":self.room},owner).get("isError",False))
            self.assertTrue(self.call(c,"synora_history",{"room":self.room},other)["isError"])
            self.assertEqual(self.rpc(c,"tools/list",{},None).status_code,401)

    def test_missing_wrong_audience_expired_and_origin(self):
        with self.client() as c:
            for token in (None,self.token(aud=["b"*64]),
                          self.token(exp=int(time.time())-60),
                          self.token(email="unknown@example.invalid"),
                          self.token(type="identity")):
                self.assertEqual(self.rpc(c,"tools/list",{},token).status_code,401)
            self.assertEqual(self.rpc(c,"tools/list",{},self.token(),
                {"Origin":"https://wrong.invalid"}).status_code,403)
            self.assertEqual(self.rpc(c,"tools/list",{},self.token(),
                {"Host":"wrong.invalid"}).status_code,403)
            self.assertEqual(c.get("/api/me",headers={"Cf-Access-Jwt-Assertion":self.token()}).status_code,404)
            self.assertEqual(self.rpc(c,"tools/list",{},None,
                {"Authorization":"Bearer opaque-not-an-assertion"}).status_code,401)
