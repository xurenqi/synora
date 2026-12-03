"""Characterize bounded one-pass context and existing retention boundary.

No new production code or model calls. Real isolated reviewed state,
including deliberately inconsistent synthetic fixture evidence. A trusted
review decision is not a deterministic semantic classifier.
"""
import unittest
from datetime import datetime,timezone
from evals.one_pass_context import prepare,finish
from synora.claim_context import ScopedClaimContext
from synora.scope_vocabulary_history import VocabularyHistory
from synora.scope_vocabulary_store import VocabularyStore
from synora.store import Conflict,encode
import test_claim_application as fixture
yes=fixture.yes
SPEC={"reports":{"audience":{"aliases":["recipient"],"values":{"ordinary":[],"audit":[]}},
                 "purpose":{"aliases":[],"values":{"training":[],"archive":[]}}},"private_notes":{}}
class OnePassBoundaryTests(unittest.TestCase):
    open=fixture.ApplicationTests.open
    obs=fixture.ApplicationTests.obs
    admit=fixture.ApplicationTests.admit
    claim=fixture.ApplicationTests.claim
    proposal=fixture.ApplicationTests.proposal
    commit=fixture.ApplicationTests.commit
    def setUp(self):
        fixture.ApplicationTests.setUp(self)
        self.v=VocabularyStore(self.spaces,self.ai)
        self.v.initialize(SPEC,VocabularyHistory(self.ai,SPEC).head(),approved=True,authorize=yes)
        self.ctx=ScopedClaimContext(self.app,self.v)
    def at(self):return datetime.now(timezone.utc).isoformat()
    def add(self,rows):
        # One reviewed synthetic observation per bounded batch.
        s,_,d=self.admit("合成测试事实："+ "；".join(r["text"] for r in rows))
        return self.commit(s,self.proposal(*[{"op":"add","claim":{**r,"from":d["at"],"until":None,"epistemic":"stated"}} for r in rows]))
    def row(self,key,text,conditions=None,topic="reports"):
        return {"topic":topic,"key":key,"text":text,"conditions":conditions or {}}
    def project(self,topics=("reports",),**kw):
        return prepare(self.ctx,"报告格式是什么？",self.at(),topics=list(topics),authorize=yes,**kw)["projection"]
    def test_unknown_scope_blocks_whole_key_and_keeps_other(self):
        self.add([self.row("format","DEFAULT_UNKNOWN_MARKER"),self.row("format","UNMAPPED_MARKER",{"mystery":"x"}),self.row("retention","KEEP_MARKER")])
        p=self.project()
        self.assertEqual(p["blocked"],[{"topic":"reports","key":"format","reason":"unmapped_scope"}])
        self.assertNotIn("DEFAULT_UNKNOWN_MARKER",encode(p));self.assertNotIn("UNMAPPED_MARKER",encode(p))
        self.assertIn("KEEP_MARKER",encode(p))
    def test_normalized_equal_and_incomparable_conflicts(self):
        self.add([self.row("equal","EQUAL_ONE",{"audience":"audit"}),self.row("equal","EQUAL_TWO",{"recipient":"audit"}),
                  self.row("mixed","MIXED_ONE",{"audience":"audit"}),self.row("mixed","MIXED_TWO",{"purpose":"training"}),
                  self.row("mixed","MIXED_DEFAULT"),self.row("safe","SAFE_MARKER")])
        p=self.project()
        self.assertEqual({(x["key"],x["reason"]) for x in p["blocked"]},{("equal","potential_conflict"),("mixed","potential_conflict")})
        for x in ("EQUAL_ONE","EQUAL_TWO","MIXED_ONE","MIXED_TWO","MIXED_DEFAULT"):self.assertNotIn(x,encode(p))
        self.assertIn("SAFE_MARKER",encode(p))
    def test_disjoint_and_nested_conditions_are_not_conflicts(self):
        self.add([self.row("format","DEFAULT"),self.row("format","AUDIT",{"audience":"audit"}),
                  self.row("format","ORDINARY",{"audience":"ordinary"}),self.row("format","AUDIT_TRAIN",{"audience":"audit","purpose":"training"})])
        p=self.project()
        self.assertEqual(p["blocked"],[])
        self.assertEqual(p["candidates"][0]["applicability"],"conditional_unresolved")
        self.assertEqual(len(p["candidates"][0]["alternatives"]),4)
    def test_explicit_topic_isolation_and_larger_bounded_context(self):
        self.add([self.row("private_note","PRIVATE_OTHER_TOPIC",topic="private_notes")])
        for i in range(0,24,6):
            self.add([self.row("note"+str(j),"合成资料编号"+str(j)+"；"+"说明"*8) for j in range(i,i+6)])
        p=self.project()
        self.assertEqual(len(p["candidates"]),24)
        self.assertNotIn("PRIVATE_OTHER_TOPIC",encode(p))
        size=len(encode(p).encode("utf-8"))
        self.assertGreater(size,3000);self.assertLessEqual(size,8192)
        print("SCALE_KEYS",24,"PROJECTION_BYTES",size)
        self.assertIn("PRIVATE_OTHER_TOPIC",encode(self.project(("private_notes",))))
        with self.assertRaises(Conflict):self.project(max_bytes=1024)
    def test_key_limit_fails_closed_no_truncation(self):
        for i in range(0,33,6):
            self.add([self.row("key"+str(j),"事实"+str(j)) for j in range(i,min(i+6,33))])
        with self.assertRaises(Conflict):self.project()
    def test_byte_limit_fails_closed_without_dropping_alternatives(self):
        self.add([self.row("large","甲"*1100),self.row("large","乙"*1100,{"audience":"audit"})])
        self.add([self.row("other","丙"*1000)])
        with self.assertRaises(Conflict):self.project()
    def test_remember_true_is_not_an_approval_and_review_can_refuse(self):
        self.add([self.row("format","默认报告使用CSV。")])
        msg="这次临时使用PDF，不改变长期偏好。";at=self.at()
        p=prepare(self.ctx,msg,at,topics=["reports"],authorize=yes)
        before=self.cap.get(self.target)
        result=finish(self.ctx,encode({"reply":"这次使用PDF。","remember":True}),msg,at,
            topics=["reports"],expected_request_sha256=p["request_sha256"],authorize=yes)
        self.assertTrue(result["remember"]);self.assertFalse(result["applied"])
        self.assertEqual(self.cap.get(self.target),before)
        s,_,d=self.admit(msg)
        wrong=self.proposal({"op":"replace","record":d["claims"][0]["record"],"claim":self.claim(d,"默认报告使用PDF。")})
        v=self.app.preview(s,wrong,authorize=yes)
        self.assertEqual(v["semantic_quality"],"not_evaluated")
        # A structurally valid wrong semantic edit can reach preview.
        with self.assertRaises(PermissionError):self.app.apply(s,wrong,v["review_digest"],approved=False,authorize=yes)
        with self.assertRaises(Conflict):self.app.apply(s,wrong,p["request_sha256"],approved=True,authorize=yes)
        self.assertEqual(self.cap.get(self.target),before)
        correct=self.proposal(labels=["current_turn"])
        q=self.app.preview(s,correct,authorize=yes)
        r=self.app.apply(s,correct,q["review_digest"],approved=True,authorize=yes)
        self.assertEqual(r["status"],"no_change");self.assertEqual(self.cap.get(self.target),before)
        self.assertEqual(self.open().apply(s,correct,q["review_digest"],approved=True,authorize=yes),r)
    def test_mixed_message_preserves_only_reviewed_durable_change(self):
        self.add([self.row("format","默认报告使用CSV。")])
        msg="今后默认XLSX；本次临时PDF。"
        s,_,d=self.admit(msg)
        candidate=self.proposal({"op":"replace","record":d["claims"][0]["record"],"claim":self.claim(d,"默认报告使用XLSX。")},labels=["current_turn"])
        r=self.commit(s,candidate)
        self.assertEqual(r["status"],"applied")
        p=self.project()
        self.assertIn("XLSX",encode(p));self.assertNotIn("PDF",encode(p));self.assertNotIn("CSV",encode(p))
    def test_snapshot_and_authorization_recheck(self):
        self.add([self.row("format","旧规则")])
        msg="报告用什么？";at=self.at()
        p=prepare(self.ctx,msg,at,topics=["reports"],authorize=yes)
        def answer(auth):
            return finish(self.ctx,'{"reply":"旧规则","remember":false}',msg,at,topics=["reports"],expected_request_sha256=p["request_sha256"],authorize=auth)
        with self.assertRaises(PermissionError):answer(lambda:False)
        self.add([self.row("other","新规则")])
        with self.assertRaises(Conflict):answer(yes)

if __name__=="__main__":unittest.main()
