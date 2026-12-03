import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import test_claim_native_application as fixture
from synora.claim_native_application import NativeApplication,SLOT
from synora.claim_vocabulary_review import VocabularyNativeReview
from synora.scope_vocabulary_history import VocabularyHistory
from synora.scope_vocabulary_store import VocabularyStore
from synora.scope_vocabulary import ScopeVocabulary
from synora.store import Conflict,encode

BASE={"reports":{"audience":{"aliases":[],"values":{"ordinary":[],"audit":[]}},
                 "purpose":{"aliases":[],"values":{"archive":[],"draft":[]}}}}
def yes():return True
def no():return False
def with_alias():
    s=deepcopy(BASE);s["reports"]["audience"]["aliases"]=["recipient"];return s

class VocabularyNativeTests(unittest.TestCase):
    # Reuse the existing private store fixture without inheriting old tests.
    open=fixture.NativeIntegrationTests.open
    admit=fixture.NativeIntegrationTests.admit
    def setUp(self):
        fixture.NativeIntegrationTests.setUp(self)
        self.v=VocabularyStore(self.spaces,self.ai)
        self.v.initialize(BASE,VocabularyHistory(self.ai,BASE).head(),approved=True,authorize=yes)
        self.review=VocabularyNativeReview(self.native,self.v)
    def extend_preview(self):
        return self.v.preview(with_alias(),reviewer="fixture reviewer",evidence="Synthetic explicit alias.",authorize=yes)
    def extend(self,p=None):
        p=p or self.extend_preview()
        return self.v.commit(p,p["review_digest"],approved=True,authorize=yes)
    def infer(self,s,conditions=(),text="报告使用CSV",key="format"):
        def complete(payload):
            data=json.loads(payload["messages"][1]["content"])
            return fixture.response([{"op":"add","claim":{"key":key,"topic":"reports","text":text,
                "epistemic":"stated","conditions":[{"key":k,"value":v} for k,v in conditions],
                "from":data["at"],"until":""}}])
        self.assertEqual(self.native.infer(s,complete,authorize=yes)["proposal_status"],"preview")
    def preview(self,s):
        return self.review.preview(s,authorize=yes)
    def apply(self,s,p,approved=True,authorize=yes):
        return self.review.apply(s,p["vocabulary_review_digest"],approved=approved,authorize=authorize)
    def call_result(self,s):
        with self.app.store.transaction(write=False) as db:
            r=self.app._row(db,s)
            return db.execute("SELECT result FROM model_calls WHERE event_seq=? AND slot=?",(r["admission_seq"],SLOT)).fetchone()[0]

    def test_unmapped_requires_vocabulary_review_without_changing_proposal(self):
        s,_=self.admit("审计报告用CSV");self.infer(s,[("recipient","audit")])
        original=self.call_result(s);p=self.preview(s)
        self.assertEqual([b["code"] for b in p["vocabulary_review"]["hard_blocks"]],["unmapped_claim_scope"])
        with self.assertRaises(Conflict):self.apply(s,p)
        self.extend()
        with self.assertRaises(Conflict):self.apply(s,p)
        q=self.preview(s)
        self.assertEqual(q["vocabulary_review"]["vocabulary_revision"],2)
        self.assertEqual(q["vocabulary_review"]["hard_blocks"],[])
        self.assertNotEqual(q["vocabulary_review_digest"],p["vocabulary_review_digest"])
        self.assertEqual(q["proposal"],p["proposal"])
        receipt=self.apply(s,q)
        self.assertEqual(receipt["revision"],2)
        self.assertEqual(self.call_result(s),original)
        self.assertEqual(self.cap.get(self.target)["attrs"]["records"][0]["conditions"],{"recipient":"audit"})
        self.assertEqual(receipt["native_call"]["vocabulary_review"]["review_digest"],q["vocabulary_review_digest"])

    def test_alias_overlap_blocked(self):
        self.extend()
        s,_=self.admit();self.infer(s,[("audience","audit")]);self.apply(s,self.preview(s))
        t,_=self.admit("审计报告改用PDF")
        self.infer(t,[("recipient","audit")],text="审计报告使用PDF")
        p=self.preview(t)
        self.assertEqual([b["code"] for b in p["vocabulary_review"]["hard_blocks"]],["normalized_scope_overlap"])
        before=self.cap.get(self.target)
        with self.assertRaises(Conflict):self.apply(t,p)
        self.assertEqual(self.cap.get(self.target),before)

    def test_incomparable_scopes_keep_retrieval_conflict(self):
        s,_=self.admit();self.infer(s,[("audience","audit")]);self.apply(s,self.preview(s))
        t,_=self.admit("归档报告使用PDF");self.infer(t,[("purpose","archive")],text="归档报告使用PDF")
        p=self.preview(t);self.assertEqual(p["vocabulary_review"]["hard_blocks"],[])
        self.apply(t,p)
        at=self.cap.get(self.target)["attrs"]["records"][-1]["from"]
        result=self.app.select(vocabulary=ScopeVocabulary(BASE),topics=["reports"],at=at,
            contexts={"reports":{"audience":"audit","purpose":"archive"}},authorize=yes)
        self.assertEqual(result["claims"],[])
        self.assertEqual(len(result["conflicts"]),1)

    def test_no_change_and_historical_receipt_after_extension(self):
        s,_=self.admit("你好")
        self.native.infer(s,lambda p:fixture.response([],["current_turn"]),authorize=yes)
        p=self.preview(s);r=self.apply(s,p)
        self.assertEqual(r["status"],"no_change");self.assertEqual(r["revision"],1)
        self.extend()
        other=VocabularyNativeReview(NativeApplication(self.open()),VocabularyStore(self.spaces,self.ai))
        self.assertEqual(other.apply(s,p["vocabulary_review_digest"],approved=True,authorize=yes),r)
        with self.assertRaises(Conflict):other.apply(s,"wrong",approved=True,authorize=yes)
        with self.assertRaises(Conflict):self.native.apply(s,p["vocabulary_review"]["native_review_digest"],approved=True,authorize=yes)
        self.assertEqual(self.cap.get(self.target)["revision"],1)

    def test_stale_vocabulary_approval_for_mapped_proposal(self):
        s,_=self.admit();self.infer(s);p=self.preview(s);self.extend()
        with self.assertRaises(Conflict):self.apply(s,p)
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        q=self.preview(s);self.assertEqual(self.apply(s,q)["revision"],2)

    def test_semantic_denial_and_revocation(self):
        s,_=self.admit();self.infer(s);p=self.preview(s);before=self.cap.get(self.target)
        with self.assertRaises(PermissionError):self.apply(s,p,approved=False)
        with self.assertRaises(PermissionError):self.apply(s,p,authorize=no)
        checks=iter([True,True,False])
        with self.assertRaises(PermissionError):self.apply(s,p,authorize=lambda:next(checks))
        self.assertEqual(self.cap.get(self.target),before)
        self.assertEqual(self.apply(s,p)["revision"],2)

    def test_stale_claim_approval(self):
        s,_=self.admit();t,_=self.admit("其他格式")
        self.infer(s);self.infer(t,key="other")
        p=self.preview(s);q=self.preview(t)
        self.apply(s,p)
        with self.assertRaises(Conflict):self.apply(t,q)
        self.assertEqual(self.cap.get(self.target)["revision"],2)

    def test_concurrent_vocabulary_extension_and_claim_apply(self):
        s,_=self.admit();self.infer(s);p=self.preview(s);v=self.extend_preview()
        start=threading.Barrier(2)
        def claim():
            start.wait(timeout=5)
            try:return ("applied",self.apply(s,p))
            except Conflict:return ("stale",None)
        def vocab():
            start.wait(timeout=5)
            return self.extend(v)
        with ThreadPoolExecutor(max_workers=2) as pool:
            a=pool.submit(claim);b=pool.submit(vocab);state,r=a.result(timeout=15);extension=b.result(timeout=15)
        self.assertEqual(extension["snapshot"]["revision"],2)
        if state=="applied":
            self.assertEqual(r["native_call"]["vocabulary_review"]["review"]["vocabulary_revision"],1)
            self.assertEqual(self.apply(s,p),r)
            self.assertEqual(self.cap.get(self.target)["revision"],2)
        else:
            self.assertEqual(self.cap.get(self.target)["revision"],1)
            self.assertEqual(self.apply(s,self.preview(s))["revision"],2)
        with self.app.store.transaction(write=False) as db:
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0],"ok")

    def test_foreign_store_rejected(self):
        other=self.chat.member("Other fixture","ai");self.spaces.provision(other)
        with self.assertRaises(PermissionError):VocabularyNativeReview(self.native,VocabularyStore(self.spaces,other))

if __name__=="__main__":unittest.main()
