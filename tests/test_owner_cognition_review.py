"""Isolated owner review tests; synthetic data and transport only."""
import json
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread
import test_structured_runtime as fixture
import test_independent_native_entry as native
from synora.cognition_review import CognitionReview
from synora.chat_web import make_handler
from synora.store import Conflict


class OwnerCognitionReviewTests(unittest.IsolatedAsyncioTestCase):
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
        self.review=CognitionReview(self.queue,authorize=lambda:self.granted)

    def complete(self,payload):
        data=json.loads(payload["messages"][1]["content"])
        return native.response([{"op":"add","claim":{
            "key":"format","topic":"reports","text":"报告使用CSV。",
            "epistemic":"stated","conditions":[],"from":data["at"],"until":""}}])

    def decision(self,p,decision):
        return {"chat_event":p["chat_event"],"review_digest":p["review_digest"],
                "decision":decision}

    async def test_approve_exact_review_and_no_duplicate_write(self):
        e,_,_=await self.task("以后报告使用CSV。")
        self.queue.infer_native(e["seq"],self.complete,authorize=native.yes)
        p=self.review.view(self.owner())
        self.assertEqual(p["state"],"review")
        self.assertTrue(p["can_approve"])
        self.assertIn("以后报告使用CSV",p["source"])
        self.assertEqual(p["edits"][0]["claim"]["text"],"报告使用CSV。")
        with self.assertRaises(Conflict):
            self.review.decide(self.owner(),{**self.decision(p,"approve"),"review_digest":"0"*64})
        self.granted=False
        with self.assertRaises(PermissionError):
            self.review.decide(self.owner(),self.decision(p,"approve"))
        self.granted=True
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        self.assertEqual(self.review.decide(self.owner(),self.decision(p,"approve"))["state"],"applied")
        self.assertEqual(self.cap.get(self.target)["revision"],2)
        with self.assertRaises(Conflict):
            self.review.decide(self.owner(),self.decision(p,"approve"))
        self.assertEqual(self.cap.get(self.target)["revision"],2)

    async def test_reject_and_pending_are_distinct(self):
        e,_,_=await self.task("以后报告使用CSV。")
        self.assertEqual(self.review.view(self.owner())["state"],"not_started")
        self.queue.infer_native(e["seq"],lambda p:None,authorize=native.yes)
        p=self.review.view(self.owner())
        self.assertEqual(p["state"],"invalid")
        self.assertFalse(p["can_approve"])
        with self.assertRaises(Conflict):
            self.review.decide(self.owner(),self.decision(p,"approve"))
        self.assertEqual(self.review.decide(self.owner(),self.decision(p,"reject"))["state"],"rejected")
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        self.assertEqual(self.queue.publish_outcomes(),1)

    async def test_http_owner_boundary_and_exact_origin(self):
        e,_,_=await self.task("以后报告使用CSV。")
        self.queue.infer_native(e["seq"],self.complete,authorize=native.yes)
        owner=self.owner()
        # Authentication is a synthetic seam; existing Access tests verify JWT.
        class Access:
            def authenticate(self,headers):
                token=headers.get("Authorization")
                if token=="fixture-owner":return owner
                if token=="fixture-other":return {"kind":"human","id":"0"*32}
                raise PermissionError("not authenticated")
        origin="https://chat.example.invalid"
        server=ThreadingHTTPServer(("127.0.0.1",0),make_handler(
            self.chat,0,origin,access=Access(),cognition_review=self.review))
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        def request(path,token=None,body=None,site=origin):
            c=HTTPConnection("127.0.0.1",server.server_address[1],timeout=4)
            headers={"Host":"chat.example.invalid","Origin":site}
            if token:headers["Authorization"]=token
            if body is not None:headers["Content-Type"]="application/json"
            try:
                c.request("POST" if body is not None else "GET",path,
                          json.dumps(body) if body is not None else None,headers)
                res=c.getresponse()
                return res.status,res.read().decode()
            finally:c.close()
        try:
            self.assertEqual(request("/settings/cognition")[0],401)
            self.assertEqual(request("/api/settings/cognition","fixture-other")[0],403)
            self.assertEqual(request("/settings/cognition","fixture-owner")[0],200)
            self.assertEqual(request("/api/settings/cognition?event=1","fixture-owner")[0],400)
            status,body=request("/api/settings/cognition","fixture-owner")
            self.assertEqual(status,200);p=json.loads(body)
            self.assertEqual(request("/api/settings/cognition","fixture-owner",
                self.decision(p,"reject"),site="https://wrong.invalid")[0],403)
            self.assertEqual(request("/api/settings/cognition","fixture-other",
                self.decision(p,"approve"))[0],403)
            self.assertEqual(request("/api/settings/cognition","fixture-owner",
                self.decision(p,"reject"))[0],200)
            self.assertEqual(self.cap.get(self.target)["revision"],1)
        finally:
            server.shutdown();thread.join(3);server.server_close()
