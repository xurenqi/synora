import asyncio
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from http.client import HTTPConnection
import json
from synora import Store, Runtime, Conflict
from synora.runtime import Reply
from synora.chat import Chat
from synora.chat_router import ChatRouter
from synora.chat_web import make_handler

class Fake:
    name="fake"
    model="test"
    def __init__(self):
        self.calls=[]
    async def complete(self,messages):
        self.calls.append(messages)
        return Reply("synthetic reply",{})

class RoutingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"test.db"
        self.store=Store(self.path)
        self.chat=Chat(self.store)
        self.human=self.chat.member("Human")
        self.ai=self.chat.member("Assistant","ai")
        self.other=self.chat.member("Other","ai")
        self.room=self.chat.room("Room",[self.human,self.ai])
        self.private=self.chat.room("Private",[self.human,self.other])
        self.runtime=Runtime(self.store)
        self.provider=Fake()
        self.runtime.register_provider(self.provider)
        self.router=ChatRouter(self.chat,self.runtime,{self.ai:"fake"})

    async def test_explicit_reply_and_reopen(self):
        self.chat.send(self.private,self.human,"SECRET_IN_OTHER_ROOM","p")
        normal=self.chat.send(self.room,self.human,"ordinary","1")
        asked=self.chat.send(self.room,self.human,"question","2",target=self.ai)
        self.chat.send(self.room,self.human,"later message","3")
        e=[e for e in self.store.events() if e["payload"]["message_seq"]==asked["seq"]][0]
        ordinary=[e for e in self.store.events() if e["payload"]["message_seq"]==normal["seq"]][0]
        self.assertIn("skipped",await self.router.handle(ordinary))
        self.assertEqual(len(self.provider.calls),0)
        receipt=await self.router.handle(e)
        self.assertEqual(len(self.provider.calls),1)
        self.assertNotIn("SECRET_IN_OTHER_ROOM",str(self.provider.calls))
        self.assertNotIn("later message",str(self.provider.calls))
        hist=self.chat.history(self.room,self.human)
        self.assertEqual(hist[-1]["sender"],self.ai)
        self.assertEqual(hist[-1]["reply_to"],asked["seq"])
        self.assertIsNone(hist[-1]["target"])
        reply_event=self.store.events()[-1]
        self.assertIn("skipped",await self.router.handle(reply_event))
        newstore=Store(self.path)
        reopened=Runtime(newstore)
        reopened.register_provider(self.provider)
        router=ChatRouter(Chat(newstore),reopened,{self.ai:"fake"})
        self.assertEqual(await router.handle(e),receipt)
        self.assertEqual(len(self.provider.calls),1)

    async def test_permissions_and_target_idempotency(self):
        with self.assertRaises(PermissionError):
            self.chat.send(self.room,self.ai,"loop","1",target=self.ai)
        with self.assertRaises(PermissionError):
            self.chat.send(self.room,self.human,"cross room","1",target=self.other)
        self.chat.send(self.room,self.human,"same","2",target=self.ai)
        with self.assertRaises(Conflict):
            self.chat.send(self.room,self.human,"same","2")
        e=self.store.events()[-1]
        self.chat.remove_member(self.room,self.ai)
        self.assertEqual(await self.router.handle(e),{"skipped":"membership revoked"})
        self.assertEqual(len(self.provider.calls),0)
        self.assertEqual(len(self.store.usage()),0)

    async def test_requester_removed_during_call_cannot_publish_reply(self):
        entered=asyncio.Event()
        release=asyncio.Event()
        class Slow(Fake):
            async def complete(self,messages):
                self.calls.append(messages)
                entered.set()
                await release.wait()
                return Reply("synthetic delayed reply",{})
        provider=Slow()
        self.runtime.register_provider(provider)
        self.chat.send(self.room,self.human,"question","midflight",target=self.ai)
        task=asyncio.create_task(self.router.handle(self.store.events()[-1]))
        await asyncio.wait_for(entered.wait(),timeout=2)
        self.chat.remove_member(self.room,self.human)
        release.set()
        with self.assertRaises(PermissionError):
            await task
        self.assertEqual(len(provider.calls),1)
        self.assertEqual(len(self.chat.history(self.room,self.ai)),1)
        self.assertEqual(len(self.store.usage()),1)

    async def test_route_binding_change_does_not_repeat(self):
        class Bad(Fake):
            async def complete(self,messages):
                self.calls.append(messages)
                raise TimeoutError("synthetic")
        bad=Bad()
        self.runtime.register_provider(bad)
        self.chat.send(self.room,self.human,"q","1",target=self.ai)
        e=self.store.events()[-1]
        with self.assertRaises(TimeoutError):
            await self.router.handle(e)
        replacement=Fake()
        replacement.name="replacement"
        self.runtime.register_provider(replacement)
        self.router.bindings[self.ai]="replacement"
        with self.assertRaises(Conflict):
            await self.router.handle(e)
        self.assertEqual(len(replacement.calls),0)

    async def test_identity_cutover_preserves_history_and_excludes_old_demo_context(self):
        from synora.chat_identity import cutover
        from synora.chat_activation import Activation, CONSUMER
        from synora.events import EventConsumer
        self.chat.send(self.room,self.human,"old demo request","old",target=self.ai)
        self.chat.send(self.room,self.ai,"I am a placeholder","oldreply")
        before=self.chat.history(self.room,self.human)
        Activation(self.store).initialize(EventConsumer(self.store,CONSUMER),{"fixture":True})
        result=cutover(self.chat,self.ai,"Assistant","Synora")
        self.assertTrue(result["changed"])
        self.assertFalse(cutover(self.chat,self.ai,"Assistant","Synora")["changed"])
        self.assertEqual([m["body"] for m in before],[m["body"] for m in self.chat.history(self.room,self.human)])
        self.assertEqual(next(m for m in self.chat.members(self.room,self.human) if m["id"]==self.ai)["name"],"Synora")
        class Labeled(Fake):
            async def complete(self,messages):
                self.calls.append(messages)
                return Reply("Synora: Synora：Hello",{})
        p=Labeled();self.runtime.register_provider(p)
        self.chat.send(self.room,self.human,"new question","new",target=self.ai)
        await self.router.handle(self.store.events()[-1])
        self.assertNotIn("placeholder",str(p.calls))
        self.assertNotIn("old demo request",str(p.calls))
        self.assertEqual(self.chat.history(self.room,self.human)[-1]["body"],"Hello")
        self.chat.send(self.room,self.human,"again","again",target=self.ai)
        await self.router.handle(self.store.events()[-1])
        self.assertIn({"role":"assistant","content":"Hello"},p.calls[-1])
        self.assertEqual(self.store.usage()[0]["provider"],"fake")

    async def test_identity_cutover_rejects_unfinished_queue(self):
        from synora.chat_identity import cutover,reply_body
        from synora.chat_activation import Activation,CONSUMER
        from synora.events import EventConsumer
        Activation(self.store).initialize(EventConsumer(self.store,CONSUMER),{"fixture":True})
        self.chat.send(self.room,self.human,"pending","pending",target=self.ai)
        with self.assertRaises(Conflict):cutover(self.chat,self.ai,"Assistant","Synora")
        self.assertEqual(reply_body("Alice: hello","Synora"),"Alice: hello")
        self.assertEqual(reply_body("Synora is a project","Synora"),"Synora is a project")
        self.assertEqual(reply_body("Synora:","Synora"),"Synora:")

class SessionTests(unittest.TestCase):
    def test_https_origin_and_cookie_revocation(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        chat=Chat(Store(Path(tmp.name)/"test.db"))
        member=chat.member("test")
        token=chat.issue_session(member)
        origin="https://chat.example.invalid"
        with ThreadingHTTPServer(("127.0.0.1",0),make_handler(chat,0,origin)) as server:
            thread=Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                def req(path,body=None,cookie=None,site=origin,host="chat.example.invalid"):
                    conn=HTTPConnection("127.0.0.1",server.server_address[1],timeout=4)
                    headers={"Host":host,"Origin":site}
                    if cookie: headers["Cookie"]=cookie
                    if body is not None: headers["Content-Type"]="application/json"
                    try:
                        conn.request("POST" if body is not None else "GET",path,
                                     json.dumps(body) if body is not None else None,headers)
                        res=conn.getresponse()
                        res.read()
                        return res.status,dict(res.getheaders())
                    finally:
                        conn.close()
                self.assertEqual(req("/api/login",{"token":token},site="https://wrong.invalid")[0],403)
                self.assertEqual(req("/api/login",{"token":token},host="wrong.invalid")[0],403)
                self.assertEqual(req("/api/me")[0],401)
                status,h=req("/api/login",{"token":token})
                self.assertEqual(status,200)
                self.assertIn("HttpOnly",h["Set-Cookie"])
                self.assertIn("Secure",h["Set-Cookie"])
                self.assertIn("SameSite=Strict",h["Set-Cookie"])
                cookie=h["Set-Cookie"].split(";")[0]
                self.assertEqual(req("/api/me",cookie=cookie)[0],200)
                self.assertEqual(req("/api/logout",{},cookie=cookie)[0],200)
                self.assertEqual(req("/api/me",cookie=cookie)[0],401)
            finally:
                server.shutdown()
                thread.join(3)
