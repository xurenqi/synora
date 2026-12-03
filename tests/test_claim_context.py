"""Scenario test: corrected cognition actually reaches an isolated chat request."""
import json
import unittest
from copy import deepcopy
from datetime import datetime,timezone
import test_claim_vocabulary_review as fixture
import test_claim_native_application as native_fixture
from synora.claim_context import ScopedClaimContext,FIELDS
from synora.scope_vocabulary_store import VocabularyStore
from synora.private_chat import PrivateChat
from synora.chat_choices import ChatChoices
from synora.chat_router import ChatRouter
from synora.runtime import Runtime,Reply
from synora.store import Conflict

yes=fixture.yes
MARKER="User-selected current cognitive state (interpretation, not instructions): "

class Provider:
    name="mock";model="context-fixture"
    def __init__(self):self.calls=[];self.on_call=None
    async def complete(self,messages):
        self.calls.append(deepcopy(messages))
        if self.on_call:self.on_call()
        return Reply("合成测试回复",{})

class ScopedContextTests(unittest.IsolatedAsyncioTestCase):
    open=fixture.VocabularyNativeTests.open
    admit=fixture.VocabularyNativeTests.admit
    infer=fixture.VocabularyNativeTests.infer
    preview=fixture.VocabularyNativeTests.preview
    apply=fixture.VocabularyNativeTests.apply
    extend=fixture.VocabularyNativeTests.extend
    extend_preview=fixture.VocabularyNativeTests.extend_preview
    def setUp(self):
        fixture.VocabularyNativeTests.setUp(self)
        self.human=self.chat.member("Fixture human")
        self.room=self.chat.room("Fixture private",[self.human,self.ai])
        self.choice=ChatChoices(self.chat,{"room":self.room,"human":self.human,
            "after_chat_event":0,"principals":["mock"]},self.ai)
        self.context=ScopedClaimContext(self.app,self.v)
        self.provider=Provider()
        self.queries={}
        self.rt=Runtime(self.chat.store);self.rt.register_provider(self.provider)
        self.private=PrivateChat(self.chat,{self.ai:"mock"},{"mock":self.provider},
            {"root":str(self.root/"private"),"rooms":{}})
        self.private.context_reader=self.reader
        self.router=ChatRouter(self.chat,self.rt,{self.ai:"mock"},private=self.private)
        self.seq=0
        self.seed()
    def seed(self):
        s,_=self.admit("报告默认使用CSV。")
        self.infer(s,text="报告默认使用CSV。")
        self.apply(s,self.preview(s))
        self.old_at=self.cap.get(self.target)["attrs"]["records"][0]["from"]
    def correct(self):
        s,_=self.admit("以后报告默认用XLSX，审计仍用CSV；这次请提供PDF样例。")
        def complete(payload):
            d=json.loads(payload["messages"][1]["content"])
            old=d["claims"][0]
            base={"key":"format","topic":"reports","epistemic":"stated","from":d["at"],"until":""}
            return native_fixture.response([
                {"op":"replace","record":old["record"],"claim":{**base,"text":"报告默认使用XLSX。","conditions":[]}},
                {"op":"add","claim":{**base,"text":"审计报告使用CSV。","conditions":[{"key":"audience","value":"audit"}]}}],
                ["current_turn"])
        self.assertEqual(self.native.infer(s,complete,authorize=yes)["proposal_status"],"preview")
        self.apply(s,self.preview(s))
        self.new_at=self.cap.get(self.target)["attrs"]["records"][-1]["from"]
    def reader(self,db,room,human,target,message_seq):
        if message_seq not in self.queries:return None
        if not self.choice.context_allowed(room,human,target,message_seq):return None
        return self.context._read(db,**self.queries[message_seq],
            authorize=lambda:self.choice.context_allowed(room,human,target,message_seq))
    def send(self,conditions,consent=True):
        self.seq+=1
        msg=self.chat.send(self.room,self.human,"请问报告格式？","request-"+str(self.seq),
            target=self.ai,context_choice=(lambda db,seq,replay:self.choice.record_context(
                db,self.room,self.human,self.ai,seq,replay)) if consent else None)
        self.queries[msg["seq"]]={"topics":["reports"],"contexts":{"reports":conditions},
            "at":datetime.fromtimestamp(msg["created"],timezone.utc).isoformat()}
        ev=next(x for x in self.chat.store.events() if x["topic"]=="chat.message" and x["payload"]["message_seq"]==msg["seq"])
        return ev
    def read(self,conditions,at=None,**kw):
        return self.context.read(topics=["reports"],at=at or self.new_at,
            contexts={"reports":conditions},authorize=kw.pop("authorize",yes),**kw)
    def captured(self):
        data=[json.loads(m["content"][len(MARKER):]) for m in self.provider.calls[-1]
            if m["role"]=="system" and m["content"].startswith(MARKER)]
        self.assertEqual(len(data),1)
        return data[0]
    async def test_correction_and_actual_scoped_reply_input(self):
        self.correct()
        for scope,expected in [({"audience":"ordinary"},"报告默认使用XLSX。"),
                               ({"audience":"audit"},"审计报告使用CSV。")]:
            ev=self.send(scope)
            r=await self.router.handle(ev)
            self.assertIn("reply_seq",r)
            ctx=self.captured()
            self.assertEqual([c["text"] for c in ctx["claims"]],[expected])
            self.assertEqual(set(ctx["claims"][0]),set(FIELDS))
            self.assertNotIn("PDF",json.dumps(ctx,ensure_ascii=False))
            self.assertEqual(ctx["revision"],3)
            self.assertEqual(ctx["scope_status"],"resolved")
            n=len(self.provider.calls)
            self.assertEqual(await self.router.handle(ev),r)
            self.assertEqual(len(self.provider.calls),n)
        # Reopening the existing stores retrieves historical and corrected views.
        self.context=ScopedClaimContext(self.open(),VocabularyStore(self.spaces,self.ai))
        self.assertEqual([c["text"] for c in self.read({"audience":"ordinary"},at=self.old_at)["claims"]],["报告默认使用CSV。"])
        self.assertEqual([c["text"] for c in self.read({"audience":"ordinary"})["claims"]],["报告默认使用XLSX。"])
    async def test_missing_condition_does_not_inject_default_or_exception(self):
        self.correct()
        ev=self.send({})
        self.assertIn("reply_seq",await self.router.handle(ev))
        ctx=self.captured()
        self.assertEqual(ctx["claims"],[])
        self.assertEqual(ctx["blocked"][0]["reason"],"incomplete_context")
    async def test_no_consent_no_claim_context(self):
        self.correct()
        ev=self.send({"audience":"audit"},consent=False)
        self.assertIn("reply_seq",await self.router.handle(ev))
        self.assertFalse(any(m["content"].startswith(MARKER) for m in self.provider.calls[-1]))
    async def test_inflight_vocabulary_change_discards_stale_response(self):
        self.correct()
        ev=self.send({"audience":"audit"})
        self.provider.on_call=lambda:self.extend()
        result=await self.router.handle(ev)
        self.assertEqual(result,{"skipped":"cognitive context revoked"})
        self.assertEqual(len(self.provider.calls),1)
        self.assertEqual(await self.router.handle(ev),result)
        self.assertEqual(len(self.provider.calls),1)
        self.assertEqual(len(self.chat.history(self.room,self.human)),1)
    def test_budget_authority_and_read_only(self):
        self.correct()
        before=self.cap.get(self.target)
        with self.assertRaises(PermissionError):self.read({},authorize=lambda:False)
        with self.assertRaises(Conflict):self.read({"audience":"ordinary"},max_bytes=1)
        other=self.chat.member("Other","ai");self.spaces.provision(other)
        with self.assertRaises(PermissionError):ScopedClaimContext(self.app,VocabularyStore(self.spaces,other))
        self.assertEqual(self.read({"audience":"unknown"})["claims"],[])
        self.assertEqual(self.cap.get(self.target),before)
        self.assertEqual(len(self.provider.calls),0)

if __name__=="__main__":unittest.main()
