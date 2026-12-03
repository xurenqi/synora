"""Existing durable intake, structured review, restart and legacy isolation.
All model replies and reviewer edits are synthetic. No production registration.
"""
import json
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from synora.claim_chat_intake import ClaimChatIntake
from synora.chat_choices import ChatChoices
from synora.chat_autonomy import Autonomy
from synora.chat_observation import ChatObservationQueue,_PREFIX
from synora.feedback import FeedbackWorker
from synora.scope_vocabulary_store import VocabularyStore
from synora.scope_vocabulary_history import VocabularyHistory
from synora.events import EventConsumer
from synora.chat_worker import serve
from synora.store import Conflict
import test_one_pass_chat_source as chat_fixture
import test_claim_application as fixture

class DurableIntakeTests(unittest.IsolatedAsyncioTestCase):
    build=chat_fixture.ChatOnePassTests.build
    open=fixture.ApplicationTests.open
    send=chat_fixture.ChatOnePassTests.send
    claim=fixture.ApplicationTests.claim
    proposal=fixture.ApplicationTests.proposal
    def setUp(self):
        fixture.ApplicationTests.setUp(self)
        self.v=VocabularyStore(self.spaces,self.ai)
        spec={"reports":{}}
        self.v.initialize(spec,VocabularyHistory(self.ai,spec).head(),approved=True,authorize=fixture.yes)
        self.human=self.chat.member("Human");self.room=self.chat.room("Private",[self.human,self.ai])
        self.choice_policy={"room":self.room,"human":self.human,"after_chat_event":0,"principals":["mock"]}
        self.policy={"after_chat_event":0,"room":self.room,"human":self.human,"target":self.target,
            "max_input_bytes":8192,"ttl_seconds":3600,"max_pending":8,"max_message_bytes":2048}
        self.model=chat_fixture.Model();self.n=0
        self.reopen()
        self.auto.set_enabled(self.room,self.human,True)
    def reopen(self,*,with_auto=True):
        self.choices=ChatChoices(self.chat,self.choice_policy,self.ai)
        self.auto=Autonomy(self.choices)
        if with_auto:self.choices.autonomy=self.auto
        self.queue=ClaimChatIntake(self.chat,self.spaces,self.policy,choices=self.choices)
        self.app=self.queue.app
        self.build()
        self.router.chat_observations=self.queue
    async def select(self,body):
        e,m=self.send(body)
        self.model.output={"reply":"收到。","remember":True}
        await self.router.handle(e)
        return e,m
    def capture(self,e):
        r=self.queue.capture_selected()
        self.assertEqual(r["status"],"pending");self.assertEqual(r["chat_event"],e["seq"])
        return r
    def admit(self,e):
        r=self.queue.drain_one()
        self.assertEqual(r["status"],"admitted");self.assertEqual(r["chat_event"],e["seq"])
        self.assertIsNone(r["feedback_event"]);self.assertIsNone(r["principal"])
        q=self.queue.next_review();self.assertEqual(q["chat_event"],e["seq"])
        return q
    def finish(self,e,q,text=None):
        d=q["input"]
        if text is None:p=self.proposal(labels=["current_turn"])
        elif not d["claims"]:p=self.proposal({"op":"add","claim":self.claim(d,text)})
        else:p=self.proposal({"op":"replace","record":d["claims"][0]["record"],"claim":self.claim(d,text)})
        v=self.queue.preview(e["seq"],p)
        r=self.queue.apply(e["seq"],p,v["review_digest"],approved=True)
        return p,v,r
    def counts(self):
        with self.app.store.transaction(write=False) as db:
            return (db.execute("SELECT count(*) FROM chat_observation_intake").fetchone()[0],
                    db.execute("SELECT count(*) FROM claim_applications_v1").fetchone()[0],
                    db.execute("SELECT count(*) FROM events WHERE topic='cognition.feedback.requested'").fetchone()[0],
                    db.execute("SELECT count(*) FROM model_calls").fetchone()[0])
    async def test_serial_admission_restart_and_outcome_reconciliation(self):
        e,m=await self.select("以后报告用CSV。")
        self.capture(e)
        e2,m2=await self.select("以后报告用XLSX。")
        self.capture(e2);self.reopen()
        q=self.admit(e);self.assertEqual(q["input"]["observation"],_PREFIX+m["body"])
        self.assertIsNone(self.queue.drain_one())
        self.reopen();self.assertEqual(self.queue.next_review(),q)
        p,v,r=self.finish(e,q,"报告用CSV。")
        self.assertEqual(r["status"],"applied");self.assertEqual(self.counts(),(2,1,0,2))
        # Simulate private commit succeeded but public metadata not published.
        self.reopen();self.assertEqual(self.queue.apply(e["seq"],p,v["review_digest"],approved=True),r)
        self.assertEqual(self.queue.publish_outcomes(),1);self.assertEqual(self.queue.publish_outcomes(),0)
        q2=self.admit(e2);self.assertEqual(q2["input"]["claims"][0]["text"],"报告用CSV。")
        self.assertEqual(q2["input"]["observation"],_PREFIX+m2["body"])
        self.finish(e2,q2,"报告用XLSX。");self.queue.publish_outcomes()
        self.assertEqual(self.counts(),(2,2,0,2))
        self.reopen();self.assertIsNone(self.queue.drain_one());self.assertIsNone(self.queue.next_review())
        e3,_=self.send("报告格式？");self.model.output={"reply":"XLSX。","remember":False}
        await self.router.handle(e3);self.assertIn("XLSX",json.dumps(self.model.calls[-1],ensure_ascii=False))
        self.assertNotIn("CSV",json.dumps(self.model.calls[-1],ensure_ascii=False))
        self.assertEqual(self.counts(),(2,2,0,3))
    async def test_existing_worker_captures_and_admits_without_legacy_feedback(self):
        e,m=self.send("以后报告用CSV。");self.model.output={"reply":"收到。","remember":True}
        consumer=EventConsumer(self.chat.store,"fixture-worker")
        r=await serve(consumer,self.router,max_events=30)
        self.assertEqual(r["state"],"idle");q=self.queue.next_review()
        self.assertEqual(q["chat_event"],e["seq"]);self.assertEqual(self.counts(),(1,1,0,1))
        self.finish(e,q,"报告用CSV。");self.reopen()
        r=await serve(EventConsumer(self.chat.store,"fixture-worker"),self.router,max_events=30)
        self.assertEqual(r["state"],"idle");self.assertEqual(self.counts(),(1,1,0,1))
        self.assertEqual(self.choices.statuses(self.room,self.human)[0]["stage"],"applied")
    async def test_revoke_admitted_no_write_then_next(self):
        e,m=await self.select("临时PDF。");self.capture(e);q=self.admit(e)
        p=self.proposal({"op":"add","claim":self.claim(q["input"],"长期PDF。")})
        v=self.queue.preview(e["seq"],p)
        self.choices.select(self.room,self.human,m["seq"],revoke=True)
        with self.assertRaises(PermissionError):self.queue.apply(e["seq"],p,v["review_digest"],approved=True)
        self.reopen();self.assertEqual(self.queue.drain_one()["status"],"revoked")
        self.assertIsNone(self.queue.next_review())
        with self.app.store.transaction(write=False) as db:
            a=self.app._row(db,q["source_event"]);self.assertEqual(json.loads(a["receipt"])["status"],"revoked")
        e2,_=await self.select("以后用CSV。");self.capture(e2);self.admit(e2)
        self.assertEqual(self.cap.get(self.target)["revision"],1)
    async def test_crash_rollback_and_deduplication(self):
        e,m=await self.select("以后用CSV。");self.capture(e)
        old=self.app._admit
        def crash(*a,**kw):
            old(*a,**kw)
            raise RuntimeError("synthetic interruption")
        with patch.object(self.app,"_admit",side_effect=crash):
            with self.assertRaises(RuntimeError):self.queue.drain_one()
        self.assertEqual(self.counts(),(1,0,0,1))
        self.reopen()
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows=list(pool.map(lambda _:self.queue.drain_one(),range(4)))
        self.assertEqual(sum(r is not None for r in rows),1)
        q=self.queue.next_review();self.assertEqual(q["chat_event"],e["seq"])
        self.assertEqual(self.counts(),(1,1,0,1))
        self.finish(e,q);self.reopen();self.assertIsNone(self.queue.drain_one())
        self.assertEqual(self.cap.get(self.target)["revision"],1)
    async def test_missing_auto_binding_or_changed_decision_denies(self):
        e,m=await self.select("以后用CSV。")
        self.reopen(with_auto=False)
        self.assertEqual(self.queue.capture(e["seq"])["reason"],"autonomy_authorization_missing")
        self.reopen()
        with self.chat.store.transaction() as db:
            db.execute("UPDATE chat_cognition_decisions SET detail='no' WHERE event_seq=?",(e["seq"],))
        self.assertEqual(self.queue.capture(e["seq"])["reason"],"reply_decision_mismatch")
        self.assertEqual(self.counts(),(0,0,0,1))
    async def test_legacy_queue_cannot_consume_structured_intake(self):
        e,m=await self.select("以后用CSV。");self.capture(e)
        legacy=self.cap.create("state","")["id"]
        worker=FeedbackWorker(self.private,{"identity":self.ai,"principals":{"mock":"mock"},"targets":[legacy],"reads":[]})
        policy={**self.policy,"target":legacy,"principals":["mock"],"max_output_tokens":512}
        old=ChatObservationQueue(self.chat,worker,policy,choices=self.choices)
        with self.assertRaises(Conflict):old.drain_one()
        with self.assertRaises(Conflict):old.capture(e["seq"])
        self.assertEqual(self.cap.get(legacy)["revision"],1)
        self.assertEqual(self.counts(),(1,0,0,1));self.admit(e)
    async def test_budget_refusal_and_policy_change(self):
        self.policy={**self.policy,"max_input_bytes":1};self.reopen()
        e,m=await self.select("以后用CSV。");self.capture(e)
        r=self.queue.drain_one();self.assertEqual((r["status"],r["reason"]),("rejected","snapshot_budget"))
        self.assertEqual(self.counts(),(1,0,0,1));self.assertIsNone(self.queue.next_review())
        with self.assertRaises(Conflict):ClaimChatIntake(self.chat,self.spaces,{**self.policy,"ttl_seconds":1800},choices=self.choices)
    async def test_explicit_review_and_exact_digest_required(self):
        e,m=await self.select("以后用CSV。");self.capture(e);q=self.admit(e)
        p=self.proposal({"op":"add","claim":self.claim(q["input"],"报告用CSV。")})
        v=self.queue.preview(e["seq"],p)
        with self.assertRaises(PermissionError):self.queue.apply(e["seq"],p,v["review_digest"],approved=False)
        with self.assertRaises(Conflict):self.queue.apply(e["seq"],p,"0"*64,approved=True)
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        self.assertEqual(self.queue.apply(e["seq"],p,v["review_digest"],approved=True)["status"],"applied")

if __name__=="__main__":unittest.main()
