"""Synthetic structured runtime and context integration; no live API."""
import json
import time
import unittest
from unittest.mock import patch
from pathlib import Path

import test_independent_native_entry as fixture
from synora.independent_native_release import IndependentNativeRelease
from synora.structured_runtime import poll_native_once
from synora.structured_chat_context import BoundClaimLookup
from synora.store import Conflict


class StructuredRuntimeTests(unittest.IsolatedAsyncioTestCase):
    open = fixture.IndependentEntryTests.open
    build = fixture.IndependentEntryTests.build
    send = fixture.IndependentEntryTests.send
    claim = fixture.IndependentEntryTests.claim
    proposal = fixture.IndependentEntryTests.proposal
    select = fixture.IndependentEntryTests.select
    capture = fixture.IndependentEntryTests.capture
    admit = fixture.IndependentEntryTests.admit
    counts = fixture.IndependentEntryTests.counts
    task = fixture.IndependentEntryTests.task
    reopen = fixture.IndependentEntryTests.reopen
    configured = fixture.IndependentEntryTests.configured

    def setUp(self):
        fixture.IndependentEntryTests.setUp(self)

    def owner(self):
        return {"kind":"human","id":self.human}

    def context_message(self, body, *, permitted):
        self.n += 1
        choice = (lambda db,seq,replay: self.choices.record_context(
            db,self.room,self.human,self.ai,seq,replay)) if permitted else None
        msg = self.chat.send(self.room,self.human,body,"lookup-"+str(self.n),
                             target=self.ai,context_choice=choice)
        return next(e["seq"] for e in self.chat.store.events()
                    if e["topic"]=="chat.message" and e["payload"]["message_seq"]==msg["seq"])

    async def test_lookup_uses_committed_claim_and_rechecks_source(self):
        e,m,_ = await self.task("以后报告使用CSV。")
        def complete(payload):
            data=json.loads(payload["messages"][1]["content"])
            return fixture.response([{"op":"add","claim":{
                "key":"format","topic":"reports","text":"报告使用CSV。",
                "epistemic":"stated","conditions":[],"from":data["at"],"until":""}}])
        self.queue.infer_native(e["seq"],complete,authorize=fixture.yes)
        p=self.queue.preview_native(e["seq"])
        self.queue.apply_native(e["seq"],p["vocabulary_review_digest"],approved=True)
        current=self.context_message("报告格式是什么？",permitted=True)
        request=BoundClaimLookup(self.queue,current,identity=self.owner(),authorize=fixture.yes)
        prepared=request.prepare()
        self.assertEqual(prepared["catalog"][0]["key"],"format")
        self.assertNotIn("报告使用CSV。",json.dumps(prepared,ensure_ascii=False))
        raw=json.dumps({"lookup":[{"key":prepared["catalog"][0]["id"],"scope":[]}]})
        resolved=request.resolve(raw,expected_request_sha256=prepared["request_sha256"])
        self.assertEqual(resolved["status"],"lookup")
        self.assertEqual(resolved["projection"][0]["projection"]["claims"][0]["text"],"报告使用CSV。")
        answer=request.finish('{"reply":"CSV","remember":false}',raw,
            expected_request_sha256=prepared["request_sha256"],
            expected_answer_sha256=resolved["answer_request_sha256"])
        self.assertEqual(answer["reply"],"CSV")
        self.choices.select(self.room,self.human,m["seq"],revoke=True)
        with self.assertRaises(Conflict):
            request.prepare()

    async def test_no_consent_or_revoked_permission(self):
        denied=self.context_message("报告格式？",permitted=False)
        with self.assertRaises(PermissionError):
            BoundClaimLookup(self.queue,denied,identity=self.owner(),authorize=fixture.yes)
        event=self.context_message("报告格式？",permitted=True)
        grant=True
        request=BoundClaimLookup(self.queue,event,identity=self.owner(),authorize=lambda:grant)
        prepared=request.prepare()
        grant=False
        with self.assertRaises(PermissionError):
            request.resolve('{"reply":"未知","remember":false}',
                expected_request_sha256=prepared["request_sha256"])

    async def test_bounded_runtime_no_replay(self):
        setup, owner=self.configured()
        e,_,_=await self.task("本轮临时使用CSV。")
        policy={"owner":self.human,"room":self.room,"identity":self.ai,
                "target":self.target,"policy_hash":self.queue.policy_hash,
                "after_chat_event":e["seq"]-1,"expires":int(time.time())+120,
                "grant":"/run/synora/synora-independent-native.enabled"}
        with patch("synora.independent_native_release.read_source_policy",return_value=policy), patch(
                "synora.independent_native_release.grant_active",return_value=True):
            release=IndependentNativeRelease(self.queue,setup,Path("/etc/synora/native.json"))
            with patch.object(release,"infer",side_effect=lambda event,**kw:
                    self.queue.infer_native(event,lambda payload:fixture.response([],["current_turn"]),
                                            authorize=fixture.yes)) as infer:
                self.assertEqual(poll_native_once(release,identity=owner)["state"],"disabled")
                self.assertEqual(poll_native_once(release,identity=owner,allow_network=True)["state"],
                                 "inference_returned")
                self.assertEqual(poll_native_once(release,identity=owner,allow_network=True)["state"],
                                 "review_required")
                infer.assert_called_once()
        self.assertEqual(self.cap.get(self.target)["revision"],1)

    async def _cutover_fixture(self, *, use_new=False, host_config=None):
        from synora.chat_observation import ChatObservationQueue
        from synora.feedback import FeedbackWorker
        from synora.chat_activation import Activation, CONSUMER
        from synora.events import EventConsumer
        from synora.structured_cutover import preview_cutover

        old=self.cap.create("state","")["id"]
        worker=FeedbackWorker(self.private,{"identity":self.ai,"principals":{"mock":"mock"},
                              "targets":[old],"reads":[]})
        legacy=ChatObservationQueue(self.chat,worker,{
            **self.policy,"target":old,"principals":["mock"],"max_output_tokens":512},
            choices=self.choices)
        event,msg=self.send("Synthetic legacy observation")
        self.choices.select(self.room,self.human,msg["seq"])
        self.assertEqual(legacy.capture_selected()["status"],"pending")
        Activation(self.chat.store).initialize(EventConsumer(self.chat.store,CONSUMER),
                                               host_config if host_config is not None else {"fixture":"cutover"})
        def preview():
            return preview_cutover(legacy,new_target=self.target,vocabulary=self.v,
                                   services_stopped=True,authorize=fixture.yes)
        with self.assertRaises(Conflict):
            preview()
        with patch("synora.chat_observation.time.time",return_value=time.time()+4000):
            self.assertEqual(legacy.drain_one()["status"],"expired")
        self.assertEqual(legacy.publish_outcomes(),1)
        with legacy.store.transaction(write=False) as db:
            before=[dict(r) for r in db.execute("SELECT * FROM chat_observation_intake")]
        plan=preview()
        self.assertEqual(plan["state"],"preflight_only")
        self.assertEqual(plan["legacy_rows"],1)
        self.assertFalse(plan["automatic_import"])
        self.assertEqual(plan["legacy_target"],old)
        self.assertEqual(plan["new_target"],self.target)
        self.assertEqual(plan,preview())
        with legacy.store.transaction(write=False) as db:
            self.assertEqual(before,[dict(r) for r in db.execute("SELECT * FROM chat_observation_intake")])
        self.assertEqual(self.cap.get(old)["revision"],1)
        self.assertEqual(self.cap.get(self.target)["revision"],1)

        from synora.structured_cutover import stage_cutover, rollback_unused_cutover
        from synora.claim_chat_intake import ClaimChatIntake
        from synora.chat_choices import ChatChoices
        kwargs={"new_target":self.target,"vocabulary":self.v,
                "services_stopped":True,"approved":True,"authorize":fixture.yes}
        with self.assertRaises(Conflict):
            stage_cutover(legacy,review_digest="wrong",**kwargs)
        staged=stage_cutover(legacy,review_digest=plan["review_digest"],**kwargs)
        self.assertEqual(staged["state"],"staged")
        with legacy.store.transaction(write=False) as db:
            self.assertEqual(before,[dict(r) for r in db.execute(
                "SELECT * FROM chat_observation_intake_legacy_v1")])
            self.assertEqual(db.execute("SELECT count(*) FROM chat_observation_intake").fetchone()[0],0)
        with self.assertRaises(Conflict):
            legacy.capture(event["seq"])
        boundary=plan["chat_boundary"]
        if host_config is not None:
            return plan,legacy
        choices=ChatChoices(self.chat,{**self.choice_policy,"after_chat_event":boundary},self.ai)
        current=ClaimChatIntake(self.chat,self.spaces,{**self.policy,"after_chat_event":boundary},
                                choices=choices,vocabulary=self.v)
        self.assertIsNone(current.next_review())
        self.assertEqual(current.capture(event["seq"])["status"],"ignored")
        if use_new:
            from synora.chat_worker import serve
            from synora.chat_router import ChatRouter
            from synora.private_chat import PrivateChat
            from synora.runtime import Runtime
            # Reuse the original worker, not the one-pass research fixture.
            provider=self.model
            rt=Runtime(self.chat.store);rt.register_provider(provider)
            private=PrivateChat(self.chat,{self.ai:"mock"},{"mock":provider},
                                {"root":str(self.root/"private"),"rooms":{}})
            router=ChatRouter(self.chat,rt,{self.ai:"mock"},private=private)
            router.chat_observations=current
            fresh,message=self.send("新版合成记录")
            choices.select(self.room,self.human,message["seq"])
            provider.output="收到"
            consumer=EventConsumer(self.chat.store,CONSUMER)
            await serve(consumer,router,max_events=30)
            self.assertEqual(current.next_review()["chat_event"],fresh["seq"])
            with self.assertRaises(Conflict):
                rollback_unused_cutover(legacy,review_digest=plan["review_digest"],
                            services_stopped=True,approved=True,authorize=fixture.yes)
            with legacy.store.transaction(write=False) as db:
                self.assertEqual(before,[dict(r) for r in db.execute(
                    "SELECT * FROM chat_observation_intake_legacy_v1")])
                self.assertEqual(db.execute("SELECT count(*) FROM chat_observation_intake").fetchone()[0],1)
            return
        result=rollback_unused_cutover(legacy,review_digest=plan["review_digest"],
                    services_stopped=True,approved=True,authorize=fixture.yes)
        self.assertEqual(result["state"],"rolled_back")
        with legacy.store.transaction(write=False) as db:
            self.assertEqual(before,[dict(r) for r in db.execute("SELECT * FROM chat_observation_intake")])
            self.assertEqual(db.execute("SELECT status FROM structured_cutover_v1").fetchone()[0],"rolled_back")
        self.assertEqual(legacy.capture(event["seq"])["status"],"expired")
        with self.assertRaises(Conflict):
            current.capture(event["seq"])


    async def test_cutover_preflight_preserves_legacy_history(self):
        await self._cutover_fixture()

    async def test_existing_worker_admits_new_record_and_refuses_unused_rollback(self):
        await self._cutover_fixture(use_new=True)

    async def test_structured_reply_direct_cached_and_ordinary_path_refused(self):
        from synora.structured_reply import respond_with_claims
        from synora.private_chat import PrivateChat,ContextRevoked
        event=self.context_message("你好",permitted=True)
        self.model.output={"reply":"你好。","remember":False}
        async def run():
            return await respond_with_claims(self.private,self.queue,event,
                identity=self.owner(),authorize=fixture.yes)
        self.assertEqual((await run()).text,"你好。")
        self.assertEqual((await run()).text,"你好。")
        self.assertEqual(len(self.model.calls),1)
        with self.queue.store.transaction(write=False) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM model_calls WHERE slot='room-reply'").fetchone()[0],1)
        source=self.chat.store.events(after=event-1,limit=1)[0]["payload"]["message_seq"]
        with self.assertRaises(ContextRevoked):
            await PrivateChat.respond(self.private,self.ai,self.room,source,event,"AI",[],
                                      requester=self.human)
        self.assertEqual(len(self.model.calls),1)

    async def test_structured_reply_two_calls_and_no_repeat(self):
        from synora.structured_reply import respond_with_claims
        e,_,_=await self.task("以后报告使用CSV。")
        def complete(payload):
            data=json.loads(payload["messages"][1]["content"])
            return fixture.response([{"op":"add","claim":{
                "key":"format","topic":"reports","text":"报告使用CSV。",
                "epistemic":"stated","conditions":[],"from":data["at"],"until":""}}])
        self.queue.infer_native(e["seq"],complete,authorize=fixture.yes)
        p=self.queue.preview_native(e["seq"])
        self.queue.apply_native(e["seq"],p["vocabulary_review_digest"],approved=True)
        event=self.context_message("报告格式是什么？",permitted=True)
        before=len(self.model.calls)
        self.model.output={"lookup":[{"key":"k1","scope":[]}]}
        def hook():
            if len(self.model.calls)==before+2:
                self.model.output={"reply":"CSV。","remember":False}
        self.model.hook=hook
        async def run():
            return await respond_with_claims(self.private,self.queue,event,
                identity=self.owner(),authorize=fixture.yes)
        self.assertEqual((await run()).text,"CSV。")
        # Prior dialogue may contain the same wording; the catalog itself must not.
        self.assertNotIn("报告使用CSV。",json.dumps([x for x in self.model.calls[before] if x["role"]=="system"],ensure_ascii=False))
        with self.chat.store.transaction(write=False) as db:
            name=db.execute("SELECT name FROM chat_members WHERE id=?",(self.ai,)).fetchone()[0]
        for call in self.model.calls[before:before+2]:
            self.assertEqual(sum("Your display name (data) is "+json.dumps(name,ensure_ascii=False) in x["content"]
                                 for x in call if x["role"]=="system"),1)
        self.assertEqual([x for x in self.model.calls[before] if x["role"]!="system"],
                         [x for x in self.model.calls[before+1] if x["role"]!="system"])
        self.assertIn("报告使用CSV。",json.dumps(self.model.calls[before+1],ensure_ascii=False))
        self.assertEqual((await run()).text,"CSV。")
        self.assertEqual(len(self.model.calls),before+2)


    async def test_structured_reply_history_boundary_and_future_excluded(self):
        from synora.structured_reply import respond_with_claims
        old=self.chat.send(self.room,self.human,"old identity fixture","history-old",target=self.ai)
        with self.chat.store.transaction() as db:
            db.execute("INSERT INTO chat_identity_boundaries VALUES(?,?,?)",
                       (self.room,self.ai,old["seq"]))
        self.chat.send(self.room,self.human,"recent user fixture","history-recent",target=self.ai)
        self.chat.send(self.room,self.ai,"recent answer fixture","history-answer")
        other=self.chat.room("Other",[self.human,self.ai])
        self.chat.send(other,self.human,"unrelated room fixture","history-other",target=self.ai)
        event=self.context_message("current fixture",permitted=True)
        self.chat.send(self.room,self.human,"future fixture","history-future",target=self.ai)
        self.model.output={"reply":"received","remember":False}
        result=await respond_with_claims(self.private,self.queue,event,
            identity=self.owner(),authorize=fixture.yes)
        self.assertEqual(result.text,"received")
        history=[m for m in self.model.calls[-1] if m["role"]!="system"]
        self.assertEqual(history,[
            {"role":"user","content":"recent user fixture"},
            {"role":"assistant","content":"recent answer fixture"},
            {"role":"user","content":"current fixture"}])
        self.assertEqual((await respond_with_claims(self.private,self.queue,event,
            identity=self.owner(),authorize=fixture.yes)).text,"received")
        self.assertEqual(len(self.model.calls),1)

    async def test_structured_reply_rejects_changed_history_after_call(self):
        from synora.structured_reply import respond_with_claims
        from synora.private_chat import ContextRevoked
        old=self.chat.send(self.room,self.human,"prior fixture","history-change",target=self.ai)
        event=self.context_message("current fixture",permitted=True)
        self.model.output={"reply":"received","remember":False}
        def hook():
            with self.chat.store.transaction() as db:
                db.execute("INSERT INTO chat_identity_boundaries VALUES(?,?,?)",
                           (self.room,self.ai,old["seq"]))
        self.model.hook=hook
        with self.assertRaises(ContextRevoked):
            await respond_with_claims(self.private,self.queue,event,
                identity=self.owner(),authorize=fixture.yes)
        self.model.hook=None
        with self.assertRaises(ContextRevoked):
            await respond_with_claims(self.private,self.queue,event,
                identity=self.owner(),authorize=fixture.yes)
        self.assertEqual(len(self.model.calls),1)

    async def test_structured_reply_rejects_changed_display_identity(self):
        from synora.structured_reply import respond_with_claims
        from synora.private_chat import ContextRevoked
        event=self.context_message("identity fixture",permitted=True)
        self.model.output={"reply":"received","remember":False}
        def hook():
            with self.chat.store.transaction() as db:
                db.execute("UPDATE chat_members SET name=? WHERE id=?",("Renamed fixture",self.ai))
        self.model.hook=hook
        with self.assertRaises(ContextRevoked):
            await respond_with_claims(self.private,self.queue,event,
                identity=self.owner(),authorize=fixture.yes)
        self.model.hook=None
        with self.assertRaises(ContextRevoked):
            await respond_with_claims(self.private,self.queue,event,
                identity=self.owner(),authorize=fixture.yes)
        self.assertEqual(len(self.model.calls),1)
