"""Offline comparison of explicit versus model-proposed cognitive retrieval.

Synthetic model responses, persisted events and existing call ledger.
No production integration or external calls.
"""
import unittest
from copy import deepcopy
from datetime import datetime,timezone
from synora.claim_context_request import ContextRequest
from synora.claim_context import ScopedClaimContext
from synora.scope_vocabulary_store import VocabularyStore
from synora.runtime import Runtime,Reply
from synora.store import Conflict,encode
import test_claim_context as fixture

yes=fixture.yes
class Provider:
    name="context-experiment";model="synthetic";max_tokens=512;structured=True
    def __init__(self):self.calls=[];self.outputs=[]
    async def complete(self,messages):
        self.calls.append(deepcopy(messages))
        value=self.outputs.pop(0)
        if isinstance(value,Exception):raise value
        return Reply(value if isinstance(value,str) else encode(value),{})

class ContextRequestTests(unittest.IsolatedAsyncioTestCase):
    open=fixture.ScopedContextTests.open
    admit=fixture.ScopedContextTests.admit
    infer=fixture.ScopedContextTests.infer
    preview=fixture.ScopedContextTests.preview
    apply=fixture.ScopedContextTests.apply
    extend=fixture.ScopedContextTests.extend
    extend_preview=fixture.ScopedContextTests.extend_preview
    seed=fixture.ScopedContextTests.seed
    reader=fixture.ScopedContextTests.reader
    correct=fixture.ScopedContextTests.correct
    def setUp(self):
        fixture.ScopedContextTests.setUp(self)
        self.correct()
        s,_=self.admit("归档编号保留原始顺序。")
        self.infer(s,text="归档编号保留原始顺序。",key="retention")
        self.apply(s,self.preview(s))
        self.request=ContextRequest(self.context)
        self.model=Provider()
        self.runtime=Runtime(self.context.store);self.runtime.register_provider(self.model)
        self.at=datetime.now(timezone.utc).isoformat()
    def first(self,message):
        return self.request.prepare(message,self.at,authorize=yes)
    def lookup(self,conditions):
        return {"kind":"lookup","queries":[{"topic":"reports","conditions":conditions}]}
    def resolve(self,p,raw,message,authorize=yes):
        return self.request.resolve(encode(raw) if isinstance(raw,dict) else raw,message,self.at,
                   expected_request_sha256=p["request_sha256"],authorize=authorize)
    def finish(self,p,r,first,answer,message,authorize=yes):
        return self.request.finish(encode(answer),encode(first),message,self.at,
                   expected_request_sha256=p["request_sha256"],expected_answer_sha256=r["answer_request_sha256"],
                   authorize=authorize)
    def event(self,message):
        return self.context.store.emit("experiment.context.request",{"message":message,"at":self.at},"fixture")
    async def run_fixture(self,seq,message,authorize=yes):
        p=self.request.prepare(message,self.at,authorize=authorize)
        first=await self.runtime.respond(self.model.name,p["messages"],event_seq=seq,slot="context-first-v1")
        result=self.request.resolve(first.text,message,self.at,expected_request_sha256=p["request_sha256"],authorize=authorize)
        if result["status"]!="lookup":return result
        answer=await self.runtime.respond(self.model.name,result["messages"],event_seq=seq,slot="context-answer-v1")
        return self.request.finish(answer.text,first.text,message,self.at,
            expected_request_sha256=p["request_sha256"],expected_answer_sha256=result["answer_request_sha256"],authorize=authorize)

    async def test_direct_reply_is_one_call_and_replay_free(self):
        message="你好呀"
        seq=self.event(message)
        self.model.outputs=[{"kind":"reply","reply":"你好！","remember":False}]
        result=await self.run_fixture(seq,message)
        self.assertEqual(result,{"status":"reply","reply":"你好！","remember":False,"applied":False})
        self.assertEqual(len(self.model.calls),1)
        self.assertNotIn("XLSX",encode(self.model.calls[0]))
        self.assertEqual(await self.run_fixture(seq,message),result)
        self.assertEqual(len(self.model.calls),1)

    async def test_requested_scope_matches_explicit_read_and_uses_two_calls(self):
        for message,scope,expected in [
            ("普通报告现在用什么格式？",{"audience":"ordinary"},"报告默认使用XLSX。"),
            ("审计报告现在用什么格式？",{"audience":"audit"},"审计报告使用CSV。")]:
            seq=self.event(message);p=self.first(message);first=self.lookup(scope)
            resolved=self.resolve(p,first,message)
            reference=self.context.read(topics=["reports"],at=self.at,contexts={"reports":scope},authorize=yes)
            self.assertEqual(resolved["projection"],reference)
            self.assertEqual(next(c["text"] for c in reference["claims"] if c["key"]=="format"),expected)
            self.assertNotIn("PDF",encode(resolved["projection"]))
            self.model.outputs=[first,{"kind":"reply","reply":expected,"remember":False}]
            n=len(self.model.calls)
            result=await self.run_fixture(seq,message)
            self.assertEqual(result["reply"],expected)
            self.assertEqual(len(self.model.calls),n+2)
            self.assertEqual(self.model.calls[-1],resolved["messages"])
            self.assertEqual(await self.run_fixture(seq,message),result)
            self.assertEqual(len(self.model.calls),n+2)
    def test_ambiguous_scope_withholds_format(self):
        message="报告用什么格式？";p=self.first(message)
        r=self.resolve(p,self.lookup({}),message)
        self.assertNotIn("format",[x["key"] for x in r["projection"]["claims"]])
        self.assertTrue(any(x["key"]=="format" and x["reason"]=="incomplete_context" for x in r["projection"]["blocked"]))
    def test_unknown_topics_values_duplicate_and_extra_fields_are_invalid(self):
        message="需要记忆吗";p=self.first(message)
        for raw in [
            self.lookup({"audience":"unknown"}),self.lookup({"fake":"audit"}),
            {"kind":"lookup","queries":[{"topic":"foreign","conditions":{}}]},
            {"kind":"lookup","queries":[]},
            {"kind":"lookup","queries":[{"topic":"reports","conditions":{}}]*2},
            {"kind":"lookup","queries":[{"topic":"reports","conditions":{}}],"at":"2020-01-01"},
            {"kind":"lookup","queries":[{"topic":"reports","conditions":{}}],"approved":True},
            {"kind":"reply","reply":"hello","remember":1},
            '{"kind":"reply","kind":"lookup","queries":[]}'
        ]:self.assertEqual(self.resolve(p,raw,message),{"status":"invalid","applied":False})
    def test_current_turn_override_is_not_a_write(self):
        message="这一次报告用PDF，不改变以后的偏好。";before=self.cap.get(self.target)
        p=self.first(message)
        result=self.resolve(p,{"kind":"reply","reply":"这次使用PDF。","remember":False},message)
        self.assertEqual(result["reply"],"这次使用PDF。")
        self.assertFalse(result["remember"]);self.assertFalse(result["applied"])
        self.assertEqual(self.cap.get(self.target),before)
        r=self.resolve(p,self.lookup({"audience":"ordinary"}),message)
        self.assertIn(message,encode(r["messages"]))
        self.assertIn("current explicit user request",r["messages"][0]["content"])
        self.assertEqual(self.cap.get(self.target),before)
    async def test_no_authorization_no_request(self):
        seq=self.event("报告格式？")
        with self.assertRaises(PermissionError):await self.run_fixture(seq,"报告格式？",authorize=lambda:False)
        self.assertEqual(self.model.calls,[])
    def test_stale_snapshot_and_revocation_before_answer(self):
        message="审计报告格式？";p=self.first(message);first=self.lookup({"audience":"audit"})
        r=self.resolve(p,first,message)
        answer={"kind":"reply","reply":"CSV","remember":False}
        with self.assertRaises(PermissionError):self.finish(p,r,first,answer,message,authorize=lambda:False)
        with self.assertRaises(Conflict):self.finish(p,r,first,answer,message+"!",authorize=yes)
        self.extend()
        with self.assertRaises(Conflict):self.resolve(p,first,message)
        with self.assertRaises(Conflict):self.finish(p,r,first,answer,message)
        self.assertNotEqual(self.first(message)["request_sha256"],p["request_sha256"])
    async def test_second_lookup_is_invalid_without_third_call(self):
        message="报告格式？";seq=self.event(message)
        self.model.outputs=[self.lookup({}),self.lookup({"audience":"audit"})]
        self.assertEqual(await self.run_fixture(seq,message),{"status":"invalid","applied":False})
        self.assertEqual(len(self.model.calls),2)
        self.assertEqual(await self.run_fixture(seq,message),{"status":"invalid","applied":False})
        self.assertEqual(len(self.model.calls),2)
    async def test_uncertain_transport_never_resends(self):
        message="审计格式？";seq=self.event(message)
        self.model.outputs=[self.lookup({"audience":"audit"}),TimeoutError("fixture")]
        with self.assertRaises(TimeoutError):await self.run_fixture(seq,message)
        self.assertEqual(len(self.model.calls),2)
        with self.assertRaises(Conflict):await self.run_fixture(seq,message)
        self.assertEqual(len(self.model.calls),2)
    def test_reopen_preserves_request_and_scope(self):
        message="审计格式？";p=self.first(message)
        old=self.resolve(p,self.lookup({"audience":"audit"}),message)
        self.context=ScopedClaimContext(self.open(),VocabularyStore(self.spaces,self.ai))
        self.request=ContextRequest(self.context)
        self.assertEqual(self.first(message),p)
        self.assertEqual(self.resolve(p,self.lookup({"audience":"audit"}),message),old)

if __name__=="__main__":unittest.main()
