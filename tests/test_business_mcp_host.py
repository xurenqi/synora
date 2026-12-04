"""Integrated business host test using signed synthetic users and no real model."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
try:
    from starlette.testclient import TestClient
    import jwt
    import mcp
except ImportError:
    raise unittest.SkipTest("optional MCP dependencies not installed")
import test_access_identity as fixture
from synora.business_host import business_host
from synora.chat_worker import read_source_policy


class BusinessHostTests(unittest.TestCase):
    setUp = fixture.AccessTests.setUp
    token = fixture.AccessTests.token
    request = fixture.AccessTests.request

    def configure(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.policy=root/"business-host.json"
        self.grants=root/"synora-business-grants.json"
        self.business_origin="https://mcp.example.invalid"
        self.config={"origin":self.business_origin,
            "identity":{"issuer":self.issuer,"audience":"b"*64,
                        "members":{self.email:self.member,
                                   "member@example.invalid":self.second}},
            "grants_path":str(self.grants)}
        self.policy.write_text(json.dumps(self.config))
        self.write_grants(self.member,self.second)

    def write_grants(self,*members):
        self.grants.write_text(json.dumps({"issuer":self.issuer,
            "audience":"b"*64,"grants":{m:int(time.time())+600 for m in members}}))

    def read_fixture(self,path,*,protected):
        self.assertTrue(protected)
        return read_source_policy(path,protected=False)

    def rpc(self,client,token,name,args):
        return client.post("/mcp",headers={
            "Accept":"application/json, text/event-stream",
            "MCP-Protocol-Version":"2025-11-25",
            "Cf-Access-Jwt-Assertion":token},json={
            "jsonrpc":"2.0","id":1,"method":"tools/call",
            "params":{"name":name,"arguments":args}})

    def result(self,response):
        self.assertEqual(response.status_code,200,response.text)
        result=response.json()["result"]
        self.assertFalse(result.get("isError",False),result)
        data=result.get("structuredContent")
        return data if data is not None else json.loads(result["content"][0]["text"])

    def test_composed_host_concurrency_revocation_and_restart(self):
        self.configure()
        owner=self.token(aud=["b"*64])
        other=self.token(aud=["b"*64],email="member@example.invalid")
        with patch("synora.business_host.read_source_policy",self.read_fixture), \
             patch("synora.business_grants.read_source_policy",self.read_fixture):
            for attempt in range(2):
                with business_host(self.access,website_origin=self.origin,
                                   policy_path=self.policy) as app:
                    with TestClient(app,base_url=self.business_origin) as client:
                        if attempt==0:
                            def query(pair):
                                token,expected=pair
                                result=self.result(self.rpc(client,token,"synora_status",{}))
                                return result["id"]==expected
                            with ThreadPoolExecutor(max_workers=4) as pool:
                                self.assertTrue(all(pool.map(query,
                                    [(owner,self.member),(other,self.second)]*4)))
                            self.assertTrue(self.rpc(client,other,"synora_history",
                                {"room":self.room}).json()["result"]["isError"])
                            self.write_grants(self.second)
                        self.assertEqual(self.rpc(client,owner,"synora_status",{}).status_code,401)
                        self.assertEqual(self.result(self.rpc(client,other,
                            "synora_status",{}))["id"],self.second)
            self.assertEqual(self.request("/api/me",self.token())[0],200)

    def test_changed_policy_and_untrusted_startup(self):
        self.configure()
        with self.assertRaises(PermissionError):
            with business_host(self.access,website_origin=self.origin,
                               policy_path=self.policy):
                self.fail("untrusted policy accepted")
        with patch("synora.business_host.read_source_policy",self.read_fixture), \
             patch("synora.business_grants.read_source_policy",self.read_fixture):
            with business_host(self.access,website_origin=self.origin,
                               policy_path=self.policy) as app:
                with TestClient(app,base_url=self.business_origin) as client:
                    token=self.token(aud=["b"*64])
                    self.assertEqual(self.result(self.rpc(client,token,
                        "synora_status",{}))["id"],self.member)
                    self.policy.write_text(json.dumps({**self.config,"origin":"https://other.invalid"}))
                    self.assertEqual(self.rpc(client,token,"synora_status",{}).status_code,401)

    def test_message_admission_and_deduplication(self):
        self.configure()
        # Synthetic worker readiness, original Chat and ChatChoices contracts.
        from synora.chat_choices import ChatChoices
        from synora.chat_live import AIUnavailable
        from types import SimpleNamespace
        live=SimpleNamespace(store=self.chat.store,
            member_ready=lambda member: member==self.ai,
            cognition_ready=lambda db,target,policy_hash: target==self.ai,
            autonomy_ready=lambda db,target,policy_hash: False)
        def admit(db,target):
            if target!=self.ai:
                raise AIUnavailable("fixture target unavailable")
        live.admit=admit
        choices=ChatChoices(self.chat,{"room":self.room,"human":self.member,
            "after_chat_event":0,"principals":["fixture"]},self.ai,
            admit=lambda db,target,policy_hash:admit(db,target))
        with patch("synora.business_host.read_source_policy",self.read_fixture), \
             patch("synora.business_grants.read_source_policy",self.read_fixture):
            with business_host(self.access,website_origin=self.origin,
                policy_path=self.policy,live=live,choices=choices) as app:
                with TestClient(app,base_url=self.business_origin) as client:
                    token=self.token(aud=["b"*64])
                    payload={"room":self.room,"target":self.ai,
                        "body":"isolated message","request_id":"c"*32,
                        "use_cognition":True}
                    first=self.result(self.rpc(client,token,"synora_send",payload))
                    again=self.result(self.rpc(client,token,"synora_send",payload))
                    self.assertEqual(first["seq"],again["seq"])
                    self.assertEqual(len(self.chat.history(self.room,self.member)),1)
                    self.assertTrue(self.rpc(client,token,"synora_send",
                        {**payload,"body":"changed"}).json()["result"]["isError"])
                    self.assertTrue(self.rpc(client,token,"synora_send",
                        {**payload,"use_cognition":False}).json()["result"]["isError"])
                    self.assertEqual(len(self.chat.history(self.room,self.member)),1)
                    self.write_grants(self.second)
                    self.assertEqual(self.rpc(client,token,"synora_send",
                        {**payload,"request_id":"d"*32}).status_code,401)
                    self.assertEqual(len(self.chat.history(self.room,self.member)),1)

    def test_real_loopback_listener_lifecycle(self):
        from http.client import HTTPConnection
        import socket
        from synora.business_listener import business_listener
        self.configure()
        token=self.token(aud=["b"*64])
        def request(port, token=None):
            conn=HTTPConnection("127.0.0.1",port,timeout=5)
            headers={"Host":"mcp.example.invalid","Content-Type":"application/json",
                "Accept":"application/json, text/event-stream",
                "MCP-Protocol-Version":"2025-11-25"}
            if token is not None:
                headers["Cf-Access-Jwt-Assertion"]=token
            try:
                conn.request("POST","/mcp",json.dumps({"jsonrpc":"2.0","id":1,
                    "method":"tools/call","params":{"name":"synora_status","arguments":{}}}),headers)
                result=conn.getresponse()
                return result.status,json.loads(result.read())
            finally:
                conn.close()
        with patch("synora.business_host.read_source_policy",self.read_fixture), \
             patch("synora.business_grants.read_source_policy",self.read_fixture):
            with business_listener(self.access,website_origin=self.origin,
                policy_path=self.policy,port=0) as port:
                self.assertEqual(request(port)[0],401)
                status,payload=request(port,token)
                self.assertEqual(status,200)
                result=payload["result"]
                self.assertFalse(result.get("isError",False),result)
                data=result.get("structuredContent")
                if data is None:
                    data=json.loads(result["content"][0]["text"])
                self.assertEqual(data["id"],self.member)
                self.write_grants(self.second)
                self.assertEqual(request(port,token)[0],401)
            with self.assertRaises(OSError):
                with socket.create_connection(("127.0.0.1",port),timeout=1):
                    pass
        self.assertEqual(self.request("/api/me",self.token())[0],200)

    def test_chat_entrypoint_reuses_live_runtime_for_optional_mcp(self):
        from synora.chat_web import main

        self.configure()
        live_config=self.policy.with_name("live.json")
        live_config.write_text(json.dumps({"cognition":{}}))
        args=["synora.chat_web","--db",str(self.chat.store.path),"serve",
            "--public-origin",self.origin,"--access-config","fixture",
            "--live-config",str(live_config),"--live-grant","fixture"]
        with patch("synora.access_identity.AccessIdentity.from_file",return_value=self.access), \
             patch("synora.chat_live.LiveChat") as runtime, \
             patch("synora.chat_web.ThreadingHTTPServer") as web, \
             patch("synora.business_listener.business_listener") as listener:
            with patch("sys.argv",args):
                main()
            listener.assert_not_called()
            with patch("sys.argv",args+["--business-mcp-policy",str(self.policy),
                                       "--business-mcp-port","8768"]):
                main()
            listener.assert_called_once_with(self.access,website_origin=self.origin,
                policy_path=str(self.policy),port=8768,live=runtime.return_value,
                choices=None,cognition_review=None)
            listener.return_value.__enter__.assert_called_once()
            listener.return_value.__exit__.assert_called_once()
            self.assertEqual(web.return_value.__enter__.return_value.serve_forever.call_count,2)
