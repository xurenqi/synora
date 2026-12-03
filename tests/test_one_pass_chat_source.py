"""Isolated orchestration test: one-pass reply -> existing consent -> original
human evidence -> existing explicit claim review. No production registration.
The test harness deliberately does not drain the legacy whole-state queue.
"""
import unittest
import json
from copy import deepcopy
from datetime import datetime,timezone
from evals.one_pass_context import prepare,finish
from synora.claim_context import ScopedClaimContext
from synora.claim_application import ClaimApplication
from synora.scope_vocabulary_store import VocabularyStore
from synora.scope_vocabulary_history import VocabularyHistory
from synora.chat_choices import ChatChoices
from synora.chat_autonomy import Autonomy
from synora.chat_observation import ChatObservationQueue,_SOURCE,_PREFIX
from synora.feedback import FeedbackWorker
from synora.private_chat import PrivateChat,ContextRevoked
from synora.chat_router import ChatRouter
from synora.runtime import Runtime,Reply
from synora.store import Conflict,encode
import test_claim_application as fixture

yes=fixture.yes
class Model:
    name="mock";model="one-pass-fixture";max_tokens=512
    def __init__(self):self.calls=[];self.output=None;self.hook=None
    async def complete(self,messages):
        self.calls.append(deepcopy(messages))
        if self.hook:self.hook()
        if isinstance(self.output,Exception):raise self.output
        return Reply(encode(self.output),{})

class TrialPrivate(PrivateChat):
    """Test-only bridge reusing existing private request table and Runtime."""
    async def respond(self,target,room,message_seq,source_seq,member_name,messages,*,requester=None,autonomous=False):
        if not autonomous:
            return await super().respond(target,room,message_seq,source_seq,member_name,messages,requester=requester,autonomous=False)
        if target!=self.trial_context.v.identity:raise ContextRevoked("identity changed")
        auth=lambda:self.autonomy.allowed(source_seq)
        if not auth():raise ContextRevoked("authorization ended")
        with self.autonomy.store.transaction(write=False) as db:
            self.autonomy.choices._scope(db,room,requester,target)
            row=db.execute("SELECT * FROM chat_messages WHERE seq=?",(message_seq,)).fetchone()
            req=db.execute("SELECT message_seq FROM chat_autonomy_requests WHERE event_seq=? AND policy_hash=?",(source_seq,self.autonomy.policy)).fetchone()
            if row is None or req is None or req[0]!=message_seq or (row["room"],row["sender"],row["target"])!=(room,requester,target):
                raise ContextRevoked("original message required")
            message=row["body"];at=datetime.fromtimestamp(row["created"],timezone.utc).isoformat()
        # Latest-only trial matches the previous holdout; not full history.
        try:p=prepare(self.trial_context,message,at,topics=["reports"],authorize=auth)
        except PermissionError as exc:raise ContextRevoked("authorization ended") from exc
        request=p["messages"][:-1]+[{"role":"system","content":"Private request binding: "+p["request_sha256"]}]+p["messages"][-1:]
        rt=self.runtimes[target];name=self.bindings[target];provider=self.providers[name]
        with rt.store.transaction() as db:
            old=db.execute("SELECT * FROM private_chat_requests WHERE source_seq=?",(source_seq,)).fetchone()
            if old:
                if (old["room"],old["message_seq"],old["provider"],old["model"],old["messages"])!=(room,message_seq,name,provider.model,encode(request)):
                    raise ContextRevoked("request snapshot changed")
                seq=old["event_seq"]
            else:
                seq=rt.store._event(db,"cognition.chat.requested",{"source_event":source_seq,"room":room,"message_seq":message_seq,"blocks":[{"id":p["snapshot"]["target"],"revision":p["snapshot"]["revision"]}]},"router")
                db.execute("INSERT INTO private_chat_requests VALUES(?,?,?,?,?,?,?)",(source_seq,room,message_seq,name,provider.model,seq,encode(request)))
        if not auth():raise ContextRevoked("authorization ended")
        raw=await rt.respond(name,request,event_seq=seq,slot="room-reply")
        try:result=finish(self.trial_context,raw.text,message,at,topics=["reports"],expected_request_sha256=p["request_sha256"],authorize=auth)
        except (PermissionError,Conflict) as exc:raise ContextRevoked("snapshot or authorization changed") from exc
        if result["status"]!="reply":return Reply("回复格式异常。",raw.usage,False,"invalid")
        return Reply(result["reply"],raw.usage,result["remember"],"yes" if result["remember"] else "no")

class ChatOnePassTests(unittest.IsolatedAsyncioTestCase):
    open=fixture.ApplicationTests.open
    obs=fixture.ApplicationTests.obs
    admit=fixture.ApplicationTests.admit
    claim=fixture.ApplicationTests.claim
    proposal=fixture.ApplicationTests.proposal
    commit=fixture.ApplicationTests.commit
    def setUp(self):
        fixture.ApplicationTests.setUp(self)
        self.app=ClaimApplication(self.spaces,self.ai,target=self.target,sources=["fixture",_SOURCE],after_event=0)
        self.v=VocabularyStore(self.spaces,self.ai)
        spec={"reports":{}}
        self.v.initialize(spec,VocabularyHistory(self.ai,spec).head(),approved=True,authorize=yes)
        s,_,d=self.admit("长期默认报告CSV。")
        self.commit(s,self.proposal({"op":"add","claim":self.claim(d,"长期默认报告CSV。")}))
        self.human=self.chat.member("Human");self.room=self.chat.room("Private",[self.human,self.ai])
        self.model=Model();self.n=0
        self.choices=ChatChoices(self.chat,{"room":self.room,"human":self.human,"after_chat_event":0,"principals":["mock"]},self.ai)
        self.auto=Autonomy(self.choices);self.choices.autonomy=self.auto
        self.auto.set_enabled(self.room,self.human,True)
        self.build()
        # Existing observation capture only. The legacy feedback target is
        # distinct and never scheduled/drained by this trial.
        legacy=self.cap.create("state","")["id"]
        worker=FeedbackWorker(self.private,{"identity":self.ai,"principals":{"mock":"mock"},"targets":[legacy],"reads":[]})
        self.queue=ChatObservationQueue(self.chat,worker,{"after_chat_event":0,"room":self.room,"human":self.human,
            "target":legacy,"principals":["mock"],"max_input_bytes":8192,"max_output_tokens":512,
            "ttl_seconds":3600,"max_pending":8,"max_message_bytes":2048},choices=self.choices)
    def build(self):
        providers={"mock":self.model};bindings={self.ai:"mock"}
        self.private=TrialPrivate(self.chat,bindings,providers,{"root":str(self.root/"private"),"rooms":{}})
        self.private.autonomy=self.auto
        self.private.trial_context=ScopedClaimContext(self.app,self.v)
        rt=Runtime(self.chat.store);rt.register_provider(self.model)
        self.router=ChatRouter(self.chat,rt,bindings,private=self.private);self.router.autonomy=self.auto
    def send(self,body):
        self.n+=1
        m=self.chat.send(self.room,self.human,body,"request-"+str(self.n),target=self.ai)
        e=next(e for e in self.chat.store.events() if e["topic"]=="chat.message" and e["payload"]["message_seq"]==m["seq"])
        return e,m
    def capture(self,event):
        receipt=self.queue.capture(event["seq"])
        self.assertEqual(receipt["status"],"pending")
        source=receipt["evidence_event"]
        def auth():
            return self.queue._source(event["seq"])[0] is not None
        self.app.admit(source,authorize=auth)
        d=self.app.input(source,authorize=auth)
        return source,d,auth,receipt
    def selected(self,event):return self.choices.source_allowed(event["seq"])
    async def test_durable_correction_and_next_reply(self):
        e,m=self.send("以后默认报告XLSX。")
        self.model.output={"reply":"收到你的更正。","remember":True}
        before=self.cap.get(self.target)
        r=await self.router.handle(e)
        self.assertIn("reply_seq",r);self.assertTrue(self.selected(e))
        self.assertEqual(before,self.cap.get(self.target))
        self.assertEqual(self.model.calls[-1][-1]["content"],m["body"])
        self.assertIn("CSV",encode(self.model.calls[-1]))
        self.assertEqual(await self.router.handle(e),r)
        self.assertEqual(len(self.model.calls),1)
        s,d,auth,receipt=self.capture(e)
        self.assertEqual(d["observation"],_PREFIX+m["body"])
        self.assertNotIn("收到你的更正",d["observation"])
        self.assertEqual(self.queue.capture(e["seq"]),receipt)
        p=self.proposal({"op":"replace","record":d["claims"][0]["record"],"claim":self.claim(d,"长期默认报告XLSX。")})
        q=self.app.preview(s,p,authorize=auth)
        a=self.app.apply(s,p,q["review_digest"],approved=True,authorize=auth)
        self.assertEqual(a["status"],"applied")
        self.build()
        self.assertEqual(await self.router.handle(e),r);self.assertEqual(len(self.model.calls),1)
        e2,_=self.send("现在默认用什么？")
        self.model.output={"reply":"XLSX。","remember":False}
        await self.router.handle(e2)
        self.assertIn("XLSX",encode(self.model.calls[-1]));self.assertNotIn("CSV",encode(self.model.calls[-1]))
        self.assertFalse(self.selected(e2))
        self.assertEqual(self.queue.capture(e2["seq"])["status"],"ignored")
        self.assertEqual(len(self.model.calls),2)
    async def test_false_retention_proposal_can_be_reviewed_no_change(self):
        e,m=self.send("这次临时PDF，不改变长期偏好。")
        self.model.output={"reply":"本次PDF。","remember":True}
        await self.router.handle(e)
        before=self.cap.get(self.target)
        s,d,auth,_=self.capture(e)
        self.assertEqual(d["observation"],_PREFIX+m["body"])
        p=self.proposal(labels=["current_turn"]);q=self.app.preview(s,p,authorize=auth)
        a=self.app.apply(s,p,q["review_digest"],approved=True,authorize=auth)
        self.assertEqual(a["status"],"no_change");self.assertEqual(before,self.cap.get(self.target))
        self.assertEqual(len(self.model.calls),1)
    async def test_revocation_during_reply_prevents_publication_and_capture(self):
        e,m=self.send("长期更正。");self.model.output={"reply":"确认。","remember":True}
        self.model.hook=lambda:self.auto.set_enabled(self.room,self.human,False)
        self.assertEqual(await self.router.handle(e),{"skipped":"cognitive context revoked"})
        self.assertEqual(len(self.chat.history(self.room,self.human)),1)
        self.assertEqual(self.queue.capture(e["seq"])["status"],"ignored")
        self.assertEqual(await self.router.handle(e),{"skipped":"cognitive context revoked"})
        self.assertEqual(len(self.model.calls),1)
    async def test_revocation_after_admission_blocks_apply(self):
        e,m=self.send("以后默认PDF。");self.model.output={"reply":"收到。","remember":True}
        await self.router.handle(e)
        s,d,auth,_=self.capture(e);before=self.cap.get(self.target)
        p=self.proposal({"op":"replace","record":d["claims"][0]["record"],"claim":self.claim(d,"默认PDF。")})
        q=self.app.preview(s,p,authorize=auth)
        self.choices.select(self.room,self.human,m["seq"],revoke=True)
        with self.assertRaises(PermissionError):self.app.apply(s,p,q["review_digest"],approved=True,authorize=auth)
        self.assertEqual(before,self.cap.get(self.target))
    async def test_invalid_reply_and_wrong_source_no_capture(self):
        e,m=self.send("测试。");self.model.output={"reply":"不合法","remember":True,"approved":True}
        await self.router.handle(e)
        self.assertFalse(self.selected(e));self.assertEqual(self.queue.capture(e["seq"])["status"],"ignored")
        self.assertEqual(len(self.model.calls),1)
        fake=self.chat.store.emit(e["topic"],e["payload"],e["actor"])
        self.assertEqual(self.queue.capture(fake)["status"],"ignored")
    async def test_uncertain_reply_is_not_resent(self):
        e,m=self.send("测试不确定。");self.model.output=TimeoutError("fixture")
        with self.assertRaises(TimeoutError):await self.router.handle(e)
        self.build()
        with self.assertRaises(Conflict):await self.router.handle(e)
        self.assertEqual(len(self.model.calls),1);self.assertFalse(self.selected(e))
        self.assertEqual(self.queue.capture(e["seq"])["status"],"ignored")

if __name__=="__main__":unittest.main()
