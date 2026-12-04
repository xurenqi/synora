"""SDK-level synthetic business MCP tests against the existing web API."""
import json
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread
try:
    from mcp import Client
except ImportError:
    raise unittest.SkipTest("optional MCP SDK not installed")
from synora.business_mcp import build_server
from synora.chat_web import make_handler
from synora.cognition_review import CognitionReview
import test_structured_runtime as fixture
import test_independent_native_entry as native


class BusinessMCPTests(unittest.IsolatedAsyncioTestCase):
    open=fixture.StructuredRuntimeTests.open
    build=fixture.StructuredRuntimeTests.build
    send=fixture.StructuredRuntimeTests.send
    claim=fixture.StructuredRuntimeTests.claim
    proposal=fixture.StructuredRuntimeTests.proposal
    select=fixture.StructuredRuntimeTests.select
    capture=fixture.StructuredRuntimeTests.capture
    admit=fixture.StructuredRuntimeTests.admit
    counts=fixture.StructuredRuntimeTests.counts
    task=fixture.StructuredRuntimeTests.task
    reopen=fixture.StructuredRuntimeTests.reopen
    owner=fixture.StructuredRuntimeTests.owner

    def setUp(self):
        fixture.StructuredRuntimeTests.setUp(self)
        self.granted=True
        self.token="fixture-owner"
        owner=self.owner()
        class Access:
            def authenticate(self,headers):
                token=headers.get("Authorization")
                if token=="fixture-owner":
                    return owner
                if token=="fixture-other":
                    return {"kind":"human","id":"0"*32}
                raise PermissionError("not authenticated")
        self.review=CognitionReview(self.queue,authorize=lambda:self.granted)
        self.server=ThreadingHTTPServer(("127.0.0.1",0),make_handler(
            self.chat,0,"https://chat.example.invalid",access=Access(),
            cognition_review=self.review))
        self.thread=Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        self.calls=[]
        self.mcp=build_server(self.request)

    def stop(self):
        self.server.shutdown()
        self.thread.join(3)
        self.server.server_close()

    def request(self,method,path,body):
        self.calls.append((method,path,body))
        c=HTTPConnection("127.0.0.1",self.server.server_address[1],timeout=4)
        headers={"Host":"chat.example.invalid","Origin":"https://chat.example.invalid",
                 "Authorization":self.token}
        if body is not None:
            headers["Content-Type"]="application/json"
        try:
            c.request(method,path,json.dumps(body) if body is not None else None,headers)
            r=c.getresponse()
            result=json.loads(r.read())
            if r.status in (401,403):
                raise PermissionError()
            if r.status!=200:
                raise RuntimeError("upstream error")
            return result
        finally:
            c.close()

    async def test_list_and_room_isolation(self):
        async with Client(self.mcp) as c:
            tools=await c.list_tools()
            self.assertEqual({x.name for x in tools.tools},{
                "synora_status","synora_rooms","synora_members","synora_history",
                "synora_send","synora_cognition_status","synora_cognition_choice",
                "synora_review","synora_review_decide"})
            result=await c.call_tool("synora_history",{"room":self.room})
            self.assertFalse(result.is_error)
            self.token="fixture-other"
            denied=await c.call_tool("synora_history",{"room":self.room})
            self.assertTrue(denied.is_error)
            self.token="invalid"
            self.assertTrue((await c.call_tool("synora_status",{})).is_error)

    async def test_send_preserves_request_and_does_not_bypass_disabled_ai(self):
        async with Client(self.mcp) as c:
            before=len(self.model.calls)
            payload={"room":self.room,"target":self.ai,"body":"synthetic request",
                     "request_id":"a"*32,"use_cognition":False}
            self.assertTrue((await c.call_tool("synora_send",payload)).is_error)
            self.assertEqual(self.calls[-1][2]["request"],"a"*32)
            self.assertEqual(len(self.model.calls),before)

    async def test_review_exact_digest_and_original_permission(self):
        event,_,_=await self.task("以后报告使用CSV。")
        def complete(payload):
            data=json.loads(payload["messages"][1]["content"])
            return native.response([{"op":"add","claim":{
                "key":"format","topic":"reports","text":"报告使用CSV。",
                "epistemic":"stated","conditions":[],"from":data["at"],"until":""}}])
        self.queue.infer_native(event["seq"],complete,authorize=native.yes)
        p=self.review.view(self.owner())
        args={"chat_event":p["chat_event"],"review_digest":p["review_digest"],
              "decision":"approve"}
        async with Client(self.mcp) as c:
            self.assertFalse((await c.call_tool("synora_review",{})).is_error)
            self.assertTrue((await c.call_tool("synora_review_decide",
                {**args,"review_digest":"0"*64})).is_error)
            self.granted=False
            self.assertTrue((await c.call_tool("synora_review_decide",args)).is_error)
            self.granted=True
            self.token="fixture-other"
            self.assertTrue((await c.call_tool("synora_review_decide",args)).is_error)
            self.token="fixture-owner"
            self.assertEqual(self.cap.get(self.target)["revision"],1)
            self.assertFalse((await c.call_tool("synora_review_decide",args)).is_error)
            self.assertEqual(self.cap.get(self.target)["revision"],2)
            self.assertTrue((await c.call_tool("synora_review_decide",args)).is_error)
            self.assertEqual(self.cap.get(self.target)["revision"],2)
