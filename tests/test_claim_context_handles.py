"""Offline handle wire acceptance; no real semantic model judgement."""
import unittest
from datetime import datetime,timezone
from synora.claim_context_handles import HandleContextRequest
from synora.claim_context_request import ContextRequest
from synora.claim_context import ScopedClaimContext
from synora.scope_vocabulary_store import VocabularyStore
from synora.store import Conflict,encode
import test_claim_context_request as fixture

yes=fixture.yes
class HandleTests(unittest.TestCase):
    open=fixture.ContextRequestTests.open
    admit=fixture.ContextRequestTests.admit
    infer=fixture.ContextRequestTests.infer
    preview=fixture.ContextRequestTests.preview
    apply=fixture.ContextRequestTests.apply
    extend=fixture.ContextRequestTests.extend
    extend_preview=fixture.ContextRequestTests.extend_preview
    seed=fixture.ContextRequestTests.seed
    reader=fixture.ContextRequestTests.reader
    correct=fixture.ContextRequestTests.correct
    def setUp(self):
        fixture.ContextRequestTests.setUp(self)
        self.request=HandleContextRequest(self.context)
        self.message="审计报告格式？"
        self.at=datetime.now(timezone.utc).isoformat()
    def prepare(self,message=None):
        return self.request.prepare(message or self.message,self.at,authorize=yes)
    def key(self,p,name):
        return next(x for x in p["catalog"] if x["key"]==name)
    def lookup_choice(self,p,name,value=None):
        k=self.key(p,name)
        return {"key":k["id"],"scope":[x["id"] for x in k["scopes"] if x["value"]==value]}
    def resolve(self,p,raw,message=None,authorize=yes):
        return self.request.resolve(raw if isinstance(raw,str) else encode(raw),
            message or self.message,self.at,expected_request_sha256=p["request_sha256"],authorize=authorize)
    def test_key_catalog_no_claim_bodies_and_stable_reopen(self):
        p=self.prepare()
        self.assertEqual([x["key"] for x in p["catalog"]],["format","retention"])
        self.assertEqual(self.key(p,"retention")["scopes"],[])
        self.assertEqual({x["value"] for x in self.key(p,"format")["scopes"]},{"audit","ordinary"})
        self.assertNotIn("XLSX",encode(p["messages"]))
        self.assertNotIn("CSV",encode(p["messages"]))
        self.assertNotIn("归档编号保留原始顺序",encode(p["messages"]))
        self.request=HandleContextRequest(ScopedClaimContext(self.open(),VocabularyStore(self.spaces,self.ai)))
        self.assertEqual(self.prepare(),p)
    def test_exact_key_and_scope_matches_original_filtered_selection(self):
        p=self.prepare()
        for value,expected in [("audit","审计报告使用CSV。"),("ordinary","报告默认使用XLSX。")]:
            r=self.resolve(p,{"lookup":[self.lookup_choice(p,"format",value)]})
            q=r["projection"][0]["projection"]
            reference=self.context.read(topics=["reports"],at=self.at,contexts={"reports":{"audience":value}},keys=["format"],authorize=yes)
            self.assertEqual(q,reference)
            self.assertEqual([x["text"] for x in q["claims"]],[expected])
            self.assertNotIn("retention",encode(r["messages"]))
    def test_missing_scope_withholds_only_selected_key(self):
        p=self.prepare();r=self.resolve(p,{"lookup":[self.lookup_choice(p,"format")]})
        q=r["projection"][0]["projection"]
        self.assertEqual(q["claims"],[])
        self.assertEqual(q["blocked"],[{"topic":"reports","key":"format","reason":"incomplete_context"}])
        self.assertNotIn("retention",encode(r["messages"]))
    def test_two_keys_same_topic_independent_scope(self):
        p=self.prepare();r=self.resolve(p,{"lookup":[self.lookup_choice(p,"retention"),self.lookup_choice(p,"format","audit")]})
        self.assertEqual([x["key"] for x in r["projection"]],["format","retention"])
        self.assertEqual([x["projection"]["claims"][0]["key"] for x in r["projection"]],["format","retention"])
    def test_unknown_cross_key_duplicate_and_contradictory_handles_invalid(self):
        p=self.prepare();a=self.lookup_choice(p,"format","audit");b=self.lookup_choice(p,"retention")
        for raw in [
            {"lookup":[{"key":"unknown","scope":[]}]},
            {"lookup":[{"key":a["key"],"scope":["audit"]}]},
            {"lookup":[{"key":b["key"],"scope":a["scope"]}]},
            {"lookup":[a,a]},
            {"lookup":[{"key":a["key"],"scope":a["scope"]*2}]},
            {"lookup":[{"key":a["key"],"scope":a["scope"]+self.lookup_choice(p,"format","ordinary")["scope"]}]},
            {"lookup":[{"key":a["key"],"scope":[],"approved":True}]},
            {"lookup":[]},
            {"kind":"lookup","queries":[{"topic":"reports","conditions":{"audience":"audit"}}]},
            {"lookup":[a],"reply":"x","remember":False},
            '{"reply":"x","remember":false,"remember":true}'
        ]:
            self.assertEqual(self.resolve(p,raw),{"status":"invalid","applied":False})
    def test_direct_reply_correction_and_temporary_override_proposal_only(self):
        before=self.cap.get(self.target)
        for message,remember in [("这次使用PDF，不改变长期偏好。",False),("以后默认用PDF。",True)]:
            p=self.prepare(message)
            r=self.resolve(p,{"reply":"好的，这次收到你的要求。","remember":remember},message)
            self.assertEqual(r["status"],"reply");self.assertEqual(r["remember"],remember)
            self.assertFalse(r["applied"])
        self.assertEqual(self.cap.get(self.target),before)
    def test_finish_only_reply_and_snapshot_revocation(self):
        p=self.prepare();raw=encode({"lookup":[self.lookup_choice(p,"format","audit")]})
        r=self.resolve(p,raw)
        def finish(answer,auth=yes):
            return self.request.finish(encode(answer),raw,self.message,self.at,
                expected_request_sha256=p["request_sha256"],expected_answer_sha256=r["answer_request_sha256"],authorize=auth)
        self.assertEqual(finish({"reply":"CSV","remember":False})["status"],"reply")
        self.assertEqual(finish({"lookup":[self.lookup_choice(p,"format")]}),{"status":"invalid","applied":False})
        with self.assertRaises(PermissionError):finish({"reply":"CSV","remember":False},lambda:False)
        self.extend()
        with self.assertRaises(Conflict):finish({"reply":"CSV","remember":False})
    def test_original_wire_unchanged_and_key_filter_budget(self):
        p=ContextRequest(self.context).prepare(self.message,self.at,authorize=yes)
        r=ContextRequest(self.context).resolve(encode({"kind":"lookup","queries":[{"topic":"reports","conditions":{"audience":"audit"}}]}),
            self.message,self.at,expected_request_sha256=p["request_sha256"],authorize=yes)
        self.assertEqual({x["key"] for x in r["projection"]["claims"]},{"format","retention"})
        with self.assertRaises(Conflict):
            self.context.read(topics=["reports"],at=self.at,contexts={"reports":{}},keys=["retention"],max_bytes=1,authorize=yes)
        with self.assertRaises(ValueError):
            self.context.read(topics=["reports"],at=self.at,contexts={"reports":{}},keys=["retention","retention"],authorize=yes)
        with self.assertRaises(PermissionError):self.request.prepare(self.message,self.at,authorize=lambda:False)

if __name__=="__main__":unittest.main()
