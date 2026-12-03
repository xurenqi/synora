"""Native proposal/receipt integration with existing durable claim intake.
Synthetic transport only, existing approval and vocabulary boundary retained.
"""
import json
import unittest
from synora.claim_chat_intake import ClaimChatIntake
from synora.claim_native_application import SLOT
from synora.chat_choices import ChatChoices
from synora.chat_autonomy import Autonomy
from synora.store import Conflict
import test_claim_chat_intake as fixture
import test_claim_native_application as native_fixture

yes=native_fixture.yes
class NativeIntakeTests(unittest.IsolatedAsyncioTestCase):
    open=fixture.DurableIntakeTests.open
    build=fixture.DurableIntakeTests.build
    send=fixture.DurableIntakeTests.send
    claim=fixture.DurableIntakeTests.claim
    proposal=fixture.DurableIntakeTests.proposal
    select=fixture.DurableIntakeTests.select
    capture=fixture.DurableIntakeTests.capture
    admit=fixture.DurableIntakeTests.admit
    counts=fixture.DurableIntakeTests.counts
    def setUp(self):
        fixture.DurableIntakeTests.setUp(self)
        self.native_calls=[]
    def reopen(self,*,with_auto=True):
        self.choices=ChatChoices(self.chat,self.choice_policy,self.ai)
        self.auto=Autonomy(self.choices)
        if with_auto:self.choices.autonomy=self.auto
        self.queue=ClaimChatIntake(self.chat,self.spaces,self.policy,choices=self.choices,vocabulary=self.v)
        self.app=self.queue.app
        self.build();self.router.chat_observations=self.queue
    async def task(self,body):
        e,m=await self.select(body);self.capture(e);q=self.admit(e)
        return e,m,q
    def transport(self,payload,text="报告使用CSV",scope=()):
        self.native_calls.append(payload)
        data=json.loads(payload["messages"][1]["content"])
        claim={"key":"format","topic":"reports","text":text,"epistemic":"stated",
            "conditions":[{"key":k,"value":v} for k,v in scope],"from":data["at"],"until":""}
        if data["claims"]:edit={"op":"replace","record":data["claims"][0]["record"],"claim":claim}
        else:edit={"op":"add","claim":claim}
        return native_fixture.response([edit])
    def fail(self,payload):
        self.native_calls.append(payload);raise TimeoutError("fixture")
    def infer(self,e,transport=None,authorize=yes):
        return self.queue.infer_native(e["seq"],transport or self.transport,authorize=authorize)
    def preview(self,e):return self.queue.preview_native(e["seq"])
    def apply(self,e,p,approved=True):
        return self.queue.apply_native(e["seq"],p["vocabulary_review_digest"],approved=approved)
    async def test_completed_native_reopen_exact_approval_and_next_reply(self):
        e,m,q=await self.task("以后报告用CSV。")
        self.assertEqual(self.queue.native_status(e["seq"])["call_status"],"not_started")
        self.assertEqual(self.infer(e)["proposal_status"],"preview")
        self.assertEqual(json.loads(self.native_calls[0]["messages"][1]["content"])["observation"],q["input"]["observation"])
        self.reopen();self.assertEqual(self.queue.native_status(e["seq"])["call_status"],"done")
        self.assertEqual(self.infer(e)["status"],"cached");self.assertEqual(len(self.native_calls),1)
        p=self.preview(e)
        with self.assertRaises(PermissionError):self.apply(e,p,False)
        with self.assertRaises(Conflict):self.queue.apply_native(e["seq"],"wrong",approved=True)
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        r=self.apply(e,p);self.assertEqual(r["status"],"applied")
        self.assertEqual(r["native_call"]["event"],q["admission_event"])
        self.assertEqual(r["native_call"]["vocabulary_review"]["review_digest"],p["vocabulary_review_digest"])
        self.reopen();self.assertEqual(self.apply(e,p),r)
        self.assertEqual(self.queue.publish_outcomes(),1);self.assertEqual(self.queue.publish_outcomes(),0)
        e2,m2,q2=await self.task("以后报告改用XLSX。")
        self.assertEqual(self.infer(e2,lambda req:self.transport(req,"报告使用XLSX"))["status"],"done")
        self.apply(e2,self.preview(e2));self.reopen()
        e3,_=self.send("报告格式？");self.model.output={"reply":"XLSX。","remember":False}
        await self.router.handle(e3)
        self.assertIn("XLSX",json.dumps(self.model.calls[-1],ensure_ascii=False))
        self.assertNotIn("CSV",json.dumps(self.model.calls[-1],ensure_ascii=False))
        self.assertEqual(self.counts(),(2,2,0,5));self.assertEqual(len(self.native_calls),2)
    async def test_uncertain_preserved_and_explicit_discard(self):
        e,m,q=await self.task("以后报告用CSV。")
        self.assertEqual(self.infer(e,self.fail)["status"],"uncertain")
        self.reopen();self.assertEqual(self.queue.native_status(e["seq"])["call_status"],"uncertain")
        with self.assertRaises(Conflict):self.infer(e)
        with self.assertRaises(Conflict):self.preview(e)
        self.assertEqual(len(self.native_calls),1);self.assertIsNone(self.queue.drain_one())
        with self.assertRaises(PermissionError):self.queue.discard_native(e["seq"],approved=False)
        self.assertEqual(self.queue.discard_native(e["seq"],approved=True)["status"],"rejected")
        self.assertEqual(self.queue.publish_outcomes(),1)
        with self.app.store.transaction(write=False) as db:
            self.assertEqual(db.execute("SELECT status FROM model_calls WHERE slot=?",(SLOT,)).fetchone()[0],"uncertain")
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        e2,m2,q2=await self.task("新的有效任务。")
        self.assertEqual(q2["input"]["claims"],[])
    async def test_pending_reservation_never_resent_or_discarded(self):
        e,m,q=await self.task("以后报告用CSV。")
        n=self.queue.native
        with self.app.store.transaction(write=False) as db:
            row=self.app._row(db,q["source_event"]);_,_,identity=n._request(db,row)
        ticket,_=n.ledger.begin(q["admission_event"],n.binding,SLOT,identity)
        self.assertIsNotNone(ticket);self.reopen()
        self.assertEqual(self.queue.native_status(e["seq"])["call_status"],"pending")
        with self.assertRaises(Conflict):self.infer(e)
        with self.assertRaises(Conflict):self.queue.discard_native(e["seq"],approved=True)
        self.assertEqual(self.native_calls,[]);self.assertIsNone(self.queue.drain_one())
    async def test_vocabulary_change_requires_fresh_review_without_resend(self):
        e,m,q=await self.task("审计报告用CSV。")
        self.infer(e,lambda req:self.transport(req,scope=[("audience","audit")]))
        p=self.preview(e);self.assertTrue(p["vocabulary_review"]["hard_blocks"])
        with self.assertRaises(Conflict):self.apply(e,p)
        spec={"reports":{"audience":{"aliases":[],"values":{"audit":[]}}}}
        v=self.v.preview(spec,reviewer="fixture",evidence="Synthetic audit condition",authorize=yes)
        self.v.commit(v,v["review_digest"],approved=True,authorize=yes)
        self.reopen()
        with self.assertRaises(Conflict):self.apply(e,p)
        new=self.preview(e);self.assertEqual(new["vocabulary_review"]["hard_blocks"],[])
        self.assertEqual(new["proposal"],p["proposal"]);self.assertNotEqual(new["vocabulary_review_digest"],p["vocabulary_review_digest"])
        self.apply(e,new);self.assertEqual(len(self.native_calls),1)
    async def test_denied_grant_and_revoked_source(self):
        e,m,q=await self.task("以后报告用CSV。")
        with self.assertRaises(PermissionError):self.infer(e,authorize=lambda:False)
        self.assertEqual(self.queue.native_status(e["seq"])["call_status"],"not_started")
        def revoke(payload):
            self.choices.select(self.room,self.human,m["seq"],revoke=True)
            return self.transport(payload)
        self.assertEqual(self.infer(e,revoke)["status"],"done")
        self.reopen()
        with self.assertRaises(PermissionError):self.preview(e)
        self.assertEqual(self.queue.drain_one()["status"],"revoked")
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        self.assertEqual(len(self.native_calls),1)
    async def test_malformed_native_done_not_applied_and_no_manual_bypass(self):
        e,m,q=await self.task("以后报告用CSV。")
        p=self.proposal({"op":"add","claim":self.claim(q["input"],"错误替代")})
        with self.assertRaises(PermissionError):self.queue.preview(e["seq"],p)
        with self.assertRaises(PermissionError):self.queue.apply(e["seq"],p,"wrong",approved=True)
        with self.assertRaises(Conflict):ClaimChatIntake(self.chat,self.spaces,self.policy,choices=self.choices)
        self.assertEqual(self.infer(e,lambda req:{"choices":[]})["proposal_status"],"invalid_envelope")
        self.reopen();self.assertEqual(self.infer(e,lambda req:self.fail(req))["status"],"cached")
        with self.assertRaises(Conflict):self.preview(e)
        self.assertEqual(self.queue.discard_native(e["seq"],approved=True)["status"],"rejected")
        self.assertEqual(self.cap.get(self.target)["revision"],1)
    async def test_temporary_no_change_from_native_receipt(self):
        e,m,q=await self.task("本次临时PDF，不改变长期偏好。")
        self.assertEqual(self.infer(e,lambda req:native_fixture.response([],["current_turn"]))["status"],"done")
        p=self.preview(e);r=self.apply(e,p)
        self.assertEqual(r["status"],"no_change");self.assertEqual(self.cap.get(self.target)["revision"],1)
        self.reopen();self.assertEqual(self.apply(e,p),r)
        self.assertEqual(self.queue.publish_outcomes(),1)

if __name__=="__main__":unittest.main()
