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
