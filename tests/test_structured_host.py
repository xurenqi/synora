"""Existing router and worker integration with synthetic model responses only."""
import json
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import test_structured_runtime as fixture
import test_independent_native_entry as native
from synora.chat_router import ChatRouter
from synora.private_chat import PrivateChat
from synora.runtime import Runtime
from synora.chat_activation import Activation,CONSUMER
from synora.events import EventConsumer
from synora.chat_worker import serve
from synora.independent_native_release import IndependentNativeRelease
from synora.cognition_review import CognitionReview


class StructuredHostTests(unittest.IsolatedAsyncioTestCase):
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
    configured=fixture.StructuredRuntimeTests.configured
    context_message=fixture.StructuredRuntimeTests.context_message

    def setUp(self):
        fixture.StructuredRuntimeTests.setUp(self)
        self.granted=True
        self.rt=Runtime(self.chat.store);self.rt.register_provider(self.model)
        self.private=PrivateChat(self.chat,{self.ai:"mock"},{"mock":self.model},
                                 {"root":str(self.root/"private"),"rooms":{}})
        self.router=ChatRouter(self.chat,self.rt,{self.ai:"mock"},private=self.private)
        self.router.bind_structured(self.queue,authorize=lambda identity,event:self.granted)
        self.consumer=EventConsumer(self.chat.store,CONSUMER)
        Activation(self.chat.store).initialize(self.consumer,{"fixture":"structured-host"})

    def complete(self,payload):
        data=json.loads(payload["messages"][1]["content"])
        return native.response([{"op":"add","claim":{
            "key":"format","topic":"reports","text":"报告使用CSV。",
            "epistemic":"stated","conditions":[],"from":data["at"],"until":""}}])

    async def test_chat_worker_review_and_lookup(self):
        setup,owner=self.configured()
        self.model.output={"reply":"收到。","remember":True}
        e,m=self.send("以后报告使用CSV。")
        policy={"owner":self.human,"room":self.room,"identity":self.ai,
                "target":self.target,"policy_hash":self.queue.policy_hash,
                "after_chat_event":e["seq"]-1,"expires":int(time.time())+120,
                "grant":"/run/synora/synora-independent-native.enabled"}
        with patch("synora.independent_native_release.read_source_policy",return_value=policy),patch(
                "synora.independent_native_release.grant_active",return_value=True):
            release=IndependentNativeRelease(self.queue,setup,Path("/etc/synora/native.json"))
            with patch.object(release,"infer",side_effect=lambda event,**kw:
                    self.queue.infer_native(event,self.complete,authorize=native.yes)) as infer:
                await serve(self.consumer,self.router,max_events=40,native_release=release)
                self.assertEqual(self.queue.next_review()["chat_event"],e["seq"])
                infer.assert_not_called()
                await serve(self.consumer,self.router,max_events=40,native_release=release,allow_native_network=True)
                infer.assert_called_once()
                await serve(self.consumer,self.router,max_events=40,native_release=release,allow_native_network=True)
                infer.assert_called_once()
            review=CognitionReview(self.queue,authorize=native.yes)
            p=review.view(owner)
            self.assertEqual(p["state"],"review")
            self.assertEqual(review.decide(owner,{"chat_event":p["chat_event"],
                "review_digest":p["review_digest"],"decision":"approve"})["state"],"applied")
            self.assertEqual(self.cap.get(self.target)["revision"],2)
        current,_=self.send("报告格式是什么？")
        before=len(self.model.calls)
        self.model.output={"lookup":[{"key":"k1","scope":[]}]}
        def hook():
            if len(self.model.calls)==before+2:
                self.model.output={"reply":"CSV。","remember":False}
        self.model.hook=hook
        first=await self.router.handle(current)
        self.assertIn("reply_seq",first)
        self.assertEqual(await self.router.handle(current),first)
        self.assertEqual(len(self.model.calls),before+2)
        with self.chat.store.transaction(write=False) as db:
            self.assertEqual(db.execute("SELECT body FROM chat_messages WHERE seq=?",
                (first["reply_seq"],)).fetchone()[0],"CSV。")

    async def test_revocation_refuses_reply_and_ordinary_chat_survives(self):
        e,_=self.send("合成消息")
        self.model.output={"reply":"不应发布","remember":True}
        self.model.hook=lambda:setattr(self,"granted",False)
        self.assertEqual(await self.router.handle(e),{"skipped":"cognitive context revoked"})
        self.assertEqual(await self.router.handle(e),{"skipped":"cognitive context revoked"})
        self.assertEqual(len(self.model.calls),1)
        self.assertIsNone(self.queue.capture_selected())
        self.model.hook=None
        self.auto.set_enabled(self.room,self.human,False)
        fresh,_=self.send("普通消息")
        self.model.output="普通回复"
        r=await self.router.handle(fresh)
        self.assertIn("reply_seq",r)
        self.assertEqual(len(self.model.calls),2)
