"""Isolated official-SDK HTTP MCP integration; no live model or real credentials."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from synora_link.mcp_host import LinkTools,build_http_app,ORIGIN
from synora_link.production import AccessGate,ManagedCredentials
from synora_link.server import Mailbox,Problem

class MCPTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        self.mail=Mailbox(root/"mail.sqlite3")
        self.creds=ManagedCredentials(root/"creds.sqlite3")
        self.creds.issue("mio")
        self.issuer="https://test.cloudflareaccess.com";self.aud="a"*64
        self.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        class Keys:
            def get_signing_key_from_jwt(inner,token):
                return SimpleNamespace(key=self.key.public_key())
        self.gate=AccessGate(self.issuer,self.aud,key_client=Keys())
        self.app=build_http_app(self.mail,self.creds,self.gate)
    def headers(self,aud=None):
        token=jwt.encode({"iss":self.issuer,"aud":[aud or self.aud],
            "iat":int(time.time()),"exp":int(time.time())+90,
            "sub":"synthetic-owner","email":"test@example.invalid","type":"app"},
            self.key,algorithm="RS256",headers={"kid":"test"})
        return {"Cf-Access-Jwt-Assertion":token,"Accept":"application/json, text/event-stream"}
    def rpc(self,c,method,params=None,headers=None):
        body={"jsonrpc":"2.0","id":1,"method":method}
        if params is not None:body["params"]=params
        return c.post("/mcp",json=body,headers=self.headers() if headers is None else headers)
    def tool(self,c,name,args):
        r=self.rpc(c,"tools/call",{"name":name,"arguments":args})
        self.assertEqual(r.status_code,200,r.text[:400])
        return r.json()["result"]
    def output(self,result):
        self.assertFalse(result.get("isError"),result)
        return result.get("structuredContent") or json.loads(result["content"][0]["text"])
    def test_direct_scope_and_revocation(self):
        tools=LinkTools(self.mail,lambda:self.creds.state()["mio"])
        one=tools.send("thread-001","request-001","测试")
        again=tools.send("thread-001","request-001","测试")
        self.assertEqual(one["id"],again["id"])
        private=self.mail.send("owner","yuexi","thread-001","request-001","private")
        with self.assertRaises(Problem):tools.read(private["id"])
        inbound=self.mail.send("yuexi","mio","thread-001","request-001","inbound")
        with self.assertRaises(Problem):tools.read(inbound["id"])
        self.creds.revoke("mio")
        with self.assertRaises(PermissionError):tools.status(one["id"])
    def test_real_mcp_auth_and_roundtrip(self):
        with TestClient(self.app,base_url=ORIGIN) as c:
            self.assertEqual(self.rpc(c,"tools/list",headers={}).status_code,401)
            self.assertEqual(self.rpc(c,"tools/list",headers=self.headers("b"*64)).status_code,401)
            bad={**self.headers(),"Origin":"https://other.invalid"}
            self.assertEqual(self.rpc(c,"tools/list",headers=bad).status_code,403)
            r=self.rpc(c,"initialize",{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"synthetic","version":"1"}})
            self.assertEqual(r.status_code,200,r.text[:500])
            self.assertIn("result",r.json())
            listed=self.rpc(c,"tools/list")
            self.assertEqual(listed.status_code,200)
            self.assertEqual({t["name"] for t in listed.json()["result"]["tools"]},{"link_send","link_status","link_read"})
            args={"conversation":"thread-001","request_key":"request-001","body":"synthetic test"}
            first=self.output(self.tool(c,"link_send",args))
            second=self.output(self.tool(c,"link_send",args))
            self.assertEqual(first["id"],second["id"])
            mid=first["id"]
            self.assertEqual(self.output(self.tool(c,"link_status",{"message_id":mid}))["state"],"queued")
            self.assertIsNone(self.output(self.tool(c,"link_read",{"message_id":mid}))["reply"])
            self.mail.claim("yuexi",mid,"claim-0001")
            self.mail.finish("yuexi",mid,"claim-0001","done",reply="synthetic reply")
            self.assertEqual(self.output(self.tool(c,"link_read",{"message_id":mid}))["reply"],"synthetic reply")
            self.creds.revoke("mio")
            self.assertEqual(self.rpc(c,"tools/list").status_code,403)
if __name__=="__main__":unittest.main()
