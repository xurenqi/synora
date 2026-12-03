import json
import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from synora.store import Store,Conflict,encode
from synora.chat import Chat
from synora.cognition import CognitiveSpaces
from synora.claim_application import ClaimApplication,KIND,EMPTY
from synora.scope_vocabulary import ScopeVocabulary

def yes():return True
def no():return False
class ApplicationTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.root=Path(d.name)
        self.chat=Chat(Store(self.root/"chat.db"));self.ai=self.chat.member("AI","ai")
        self.spaces=CognitiveSpaces(self.chat,self.root/"private");self.spaces.provision(self.ai)
        self.cap=self.spaces.bind(self.ai,"fixture",writable=True)
        self.target=self.cap.create(KIND,"",EMPTY)["id"]
        self.app=self.open()
    def open(self,**kw):
        return ClaimApplication(self.spaces,self.ai,target=self.target,sources=["fixture"],after_event=0,**kw)
    def obs(self,body="以后报告用CSV",source="fixture"):
        b=self.spaces.record_evidence(self.ai,"observation",body,source=source)
        s=next(x["seq"] for x in self.cap.events() if x["topic"]=="block.changed" and x["payload"]["id"]==b["id"])
        return s,b
    def admit(self,body="以后报告用CSV"):
        s,b=self.obs(body);self.app.admit(s,authorize=yes)
        return s,b,self.app.input(s,authorize=yes)
    def claim(self,data,text="报告用CSV",key="format",conditions=None):
        return {"key":key,"topic":"reports","text":text,"epistemic":"stated","conditions":conditions or {},"from":data["at"],"until":None}
    def proposal(self,*ops,labels=()):
        return encode({"edits":list(ops),"nonpersistent":list(labels)})
    def commit(self,s,p):
        v=self.app.preview(s,p,authorize=yes)
        return self.app.apply(s,p,v["review_digest"],approved=True,authorize=yes)
    def seed(self):
        s,b,d=self.admit()
        p=self.proposal({"op":"add","claim":self.claim(d)},{"op":"add","claim":self.claim(d,"保留原始记录","retention")})
        self.commit(s,p)
        return s,b
    def test_real_observation_lineage_and_reopen(self):
        s,b=self.seed()
        old=self.cap.get(self.target)
        s2,b2,d=self.admit("以后报告默认XLSX，审计仍用CSV；这次给PDF样例")
        p=self.proposal({"op":"replace","record":"r2.1","claim":self.claim(d,"报告默认XLSX")},
                        {"op":"add","claim":self.claim(d,"审计报告用CSV",conditions={"use":"audit"})},labels=["current_turn"])
        v=self.app.preview(s2,p,authorize=yes)
        self.assertEqual(self.cap.get(self.target),old)
        result=self.app.apply(s2,p,v["review_digest"],approved=True,authorize=yes)
        self.assertEqual(result["revision"],3)
        reopened=self.open()
        self.assertEqual(reopened.apply(s2,p,v["review_digest"],approved=True,authorize=yes),result)
        rows=self.cap.get(self.target)["attrs"]["records"]
        self.assertEqual(rows[0]["until"],d["at"]);self.assertEqual(rows[0]["closed_by"]["source_event"],s2)
        self.assertEqual(rows[1],old["attrs"]["records"][1])
        self.assertEqual(rows[2]["evidence_id"],b2["id"]);self.assertEqual(rows[2]["source_event"],s2)
        self.assertEqual(rows[3]["conditions"],{"use":"audit"})
        self.assertEqual(self.cap.get(b["id"]),b);self.assertEqual(self.cap.get(b2["id"]),b2)
        self.assertEqual(len(self.cap.history(self.target)),3)
        self.assertEqual(len([e for e in self.cap.events() if e["topic"]=="cognition.claim.finished"]),2)
        self.assertEqual(self.chat.store.list(),[])
        voc=ScopeVocabulary({"reports":{"use":{"aliases":[],"values":{"audit":[],"ordinary":[]}}}})
        for ctx,expected in [({"use":"audit"},"审计报告用CSV"),({"use":"ordinary"},"报告默认XLSX")]:
            q=reopened.select(vocabulary=voc,topics=["reports"],at=d["at"],contexts={"reports":ctx},authorize=yes)
            self.assertEqual(next(x["text"] for x in q["claims"] if x["key"]=="format"),expected)
        q=reopened.select(vocabulary=voc,topics=["reports"],at=d["at"],contexts={"reports":{}},authorize=yes)
        self.assertTrue(any(x["key"]=="format" for x in q["blocked"]))
    def test_no_change_and_exact_replay(self):
        s,b,d=self.admit("今天好")
        p=self.proposal(labels=["current_turn"])
        v=self.app.preview(s,p,authorize=yes)
        a=self.app.apply(s,p,v["review_digest"],approved=True,authorize=yes)
        self.assertEqual(a["status"],"no_change");self.assertEqual(a["revision"],1)
        self.assertEqual(self.open().apply(s,p,v["review_digest"],approved=True,authorize=yes),a)
        with self.assertRaises(Conflict):self.app.apply(s,p+" ",v["review_digest"],approved=True,authorize=yes)
        self.assertEqual(len(self.cap.history(self.target)),1)
    def test_revocation_is_terminal(self):
        s,b,d=self.admit()
        p=self.proposal({"op":"add","claim":self.claim(d)})
        v=self.app.preview(s,p,authorize=yes)
        with self.assertRaises(PermissionError):self.app.apply(s,p,v["review_digest"],approved=False,authorize=yes)
        count=iter([True,False])
        with self.assertRaises(PermissionError):self.app.apply(s,p,v["review_digest"],approved=True,authorize=lambda:next(count))
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        a=self.app.revoke(s,authorize=yes)
        self.assertEqual(a["status"],"revoked")
        self.assertEqual(self.open().revoke(s,authorize=yes),a)
        with self.assertRaises(Conflict):self.app.apply(s,p,v["review_digest"],approved=True,authorize=yes)
    def test_stale_base_and_approval_digest(self):
        s,b,d=self.admit();s2,b2,d2=self.admit("另一条")
        p=self.proposal({"op":"add","claim":self.claim(d)})
        p2=self.proposal({"op":"add","claim":self.claim(d2,"其他","other")})
        v=self.app.preview(s,p,authorize=yes)
        v2=self.app.preview(s2,p2,authorize=yes)
        with self.assertRaises(Conflict):self.app.apply(s,p,"wrong",approved=True,authorize=yes)
        self.app.apply(s,p,v["review_digest"],approved=True,authorize=yes)
        with self.assertRaises(Conflict):self.app.apply(s2,p2,v2["review_digest"],approved=True,authorize=yes)
        self.assertEqual(self.cap.get(self.target)["revision"],2)
    def test_evidence_scope_and_duplicate(self):
        s,b=self.obs(source="wrong")
        with self.assertRaises(PermissionError):self.app.admit(s,authorize=yes)
        s,b=self.obs();fake=self.app.store.emit("block.changed",{"id":b["id"],"revision":1},"external:fixture")
        with self.assertRaises(PermissionError):self.app.admit(fake,authorize=yes)
        with self.assertRaises(PermissionError):self.app.admit(s,authorize=no)
        a=self.app.admit(s,authorize=yes)
        self.assertEqual(self.open().admit(s,authorize=yes),a)
        self.app.store.update(b["id"],1,body="changed")
        with self.assertRaises(PermissionError):self.app.input(s,authorize=yes)
    def test_atomic_rollback_after_revision_before_receipt(self):
        s,b,d=self.admit();p=self.proposal({"op":"add","claim":self.claim(d)})
        v=self.app.preview(s,p,authorize=yes)
        with patch.object(self.app,"_finish",side_effect=RuntimeError("injected failure")):
            with self.assertRaises(RuntimeError):self.app.apply(s,p,v["review_digest"],approved=True,authorize=yes)
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        self.assertEqual(len(self.cap.history(self.target)),1)
        self.assertFalse(any(e["topic"]=="cognition.claim.finished" for e in self.cap.events()))
        self.assertEqual(self.open().apply(s,p,v["review_digest"],approved=True,authorize=yes)["revision"],2)
    def test_concurrent_exact_commit_once(self):
        s,b,d=self.admit();p=self.proposal({"op":"add","claim":self.claim(d)})
        v=self.app.preview(s,p,authorize=yes)
        def do(_):return self.open().apply(s,p,v["review_digest"],approved=True,authorize=yes)
        with ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(do,range(4)))
        self.assertTrue(all(x==rows[0] for x in rows))
        self.assertEqual(len(self.cap.history(self.target)),2)
        self.assertEqual(len([e for e in self.cap.events() if e["topic"]=="cognition.claim.finished"]),1)
    def test_untracked_target_and_invalid_proposal(self):
        s,b,d=self.admit()
        p=self.proposal({"op":"add","claim":self.claim(d)},{"op":"close","record":"missing","at":d["at"]})
        with self.assertRaises(Conflict):self.app.preview(s,p,authorize=yes)
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        self.cap.update(self.target,1,attrs=EMPTY)
        with self.assertRaises(Conflict):self.open()
    def test_authorization_and_separate_policy(self):
        s,b,d=self.admit()
        with self.assertRaises(PermissionError):self.app.input(s,authorize=no)
        other=ClaimApplication(self.spaces,self.ai,target=self.target,sources=["fixture","other"],after_event=0)
        with self.assertRaises(PermissionError):other.input(s,authorize=yes)
        legacy=self.cap.create("state","legacy")
        with self.assertRaises(PermissionError):ClaimApplication(self.spaces,self.ai,target=legacy["id"],sources=["fixture"],after_event=0)
