"""Isolated impact review; fixture claims, no provider calls."""
import json
import unittest
from copy import deepcopy
from datetime import datetime,timedelta
from unittest.mock import patch
import test_claim_native_application as fixture
from synora.claim_application import ClaimApplication,KIND,EMPTY
from synora.scope_vocabulary_history import VocabularyHistory
from synora.scope_vocabulary_store import VocabularyStore,TOPIC
from synora.scope_vocabulary_impact import VocabularyImpactReview,IMPACT_TOPIC
from synora.scope_vocabulary import ScopeVocabulary
from synora.store import Conflict,encode

BASE={"reports":{"audience":{"aliases":[],"values":{"ordinary":[],"audit":[]}},
                 "purpose":{"aliases":[],"values":{"archive":[],"draft":[]}}}}
def yes():return True
def extension():
    s=deepcopy(BASE);s["reports"]["audience"]["aliases"]=["recipient"];return s

class VocabularyImpactTests(unittest.TestCase):
    open=fixture.NativeIntegrationTests.open
    def setUp(self):
        fixture.NativeIntegrationTests.setUp(self)
        self.v=VocabularyStore(self.spaces,self.ai)
        self.v.initialize(BASE,VocabularyHistory(self.ai,BASE).head(),approved=True,authorize=yes)
        self.impact=VocabularyImpactReview(self.v)

    def new_target(self):
        t=self.cap.create(KIND,"",EMPTY)["id"]
        return ClaimApplication(self.spaces,self.ai,target=t,sources=["fixture"],after_event=0)

    def seed(self,conditions,text="报告使用CSV",*,app=None,key="format",offset=0,duration=None):
        app=app or self.app
        evidence=self.spaces.record_evidence(self.ai,"observation",text,source="fixture")
        seq=next(e["seq"] for e in self.cap.events() if e["topic"]=="block.changed" and e["payload"]["id"]==evidence["id"])
        app.admit(seq,authorize=yes);data=app.input(seq,authorize=yes)
        start=datetime.fromisoformat(data["at"])+timedelta(days=offset)
        end=(start+timedelta(days=duration)).isoformat() if duration is not None else None
        p=encode({"edits":[{"op":"add","claim":{"key":key,"topic":"reports","text":text,
            "epistemic":"stated","conditions":conditions,"from":start.isoformat(),"until":end}}],"nonpersistent":[]})
        q=app.preview(seq,p,authorize=yes)
        app.apply(seq,p,q["review_digest"],approved=True,authorize=yes)
        return app.store.get(app.target)

    def preview(self,spec=None):
        return self.impact.preview(extension() if spec is None else spec,reviewer="fixture reviewer",
             evidence="Reviewed synthetic alias mapping.",authorize=yes)
    def commit(self,p,*,authorize=yes,approved=True):
        return self.impact.commit(p,p["review_digest"],approved=approved,authorize=authorize)
    def counts(self):
        with self.v.store.transaction(write=False) as db:
            return [db.execute("SELECT count(*) FROM events WHERE topic=?",(t,)).fetchone()[0] for t in (TOPIC,IMPACT_TOPIC)]

    def test_mapping_unblocks_and_preserves_original_claim(self):
        before=self.seed({"recipient":"audit"})
        at=before["attrs"]["records"][0]["from"]
        def select(v):
            return self.app.select(vocabulary=v,topics=["reports"],at=at,contexts={"reports":{"audience":"audit"}},authorize=yes)
        self.assertEqual(select(ScopeVocabulary(BASE))["blocked"][0]["reason"],"unmapped_claim_scope")
        p=self.preview()
        self.assertEqual(self.counts(),[1,0])
        t=p["review"]["targets"][0]
        self.assertEqual(t["mapping_changes"],[{"record":before["attrs"]["records"][0]["record"],"before":None,"after":{"audience":"audit"}}])
        self.assertEqual(t["hard_blocks"],[])
        r=self.commit(p)
        self.assertEqual(r["snapshot"]["revision"],2)
        self.assertEqual(self.app.store.get(self.target),before)
        self.assertEqual(select(ScopeVocabulary(self.v.read(authorize=yes)["snapshot"]["spec"]))["claims"][0]["text"],"报告使用CSV")
        self.assertEqual(self.counts(),[2,1])
        with self.v.store.transaction(write=False) as db:
            e=db.execute("SELECT payload FROM events WHERE seq=?",(r["impact_event"],)).fetchone()
            audit=json.loads(e[0])
        self.assertEqual(audit["review"],p["review"])
        self.assertEqual(audit["review_digest"],p["review_digest"])

    def test_collision_in_second_target_blocks_all_changes(self):
        other=self.new_target()
        self.seed({"audience":"audit"},app=other)
        self.seed({"recipient":"audit"},"审计报告使用PDF",app=other)
        before=self.v.read(authorize=yes);state=other.store.get(other.target)
        p=self.preview()
        self.assertEqual(len(p["review"]["targets"]),2)
        t=next(t for t in p["review"]["targets"] if t["target"]==other.target)
        self.assertEqual(t["hard_blocks"][0]["code"],"new_normalized_scope_overlap")
        with self.assertRaises(Conflict):self.commit(p)
        self.assertEqual(self.v.read(authorize=yes),before)
        self.assertEqual(other.store.get(other.target),state)
        self.assertEqual(self.counts(),[1,0])

    def test_disjoint_intervals_not_blocked(self):
        self.seed({"audience":"audit"},offset=1,duration=1)
        self.seed({"recipient":"audit"},"后来审计报告用PDF",offset=3)
        p=self.preview()
        self.assertEqual(p["review"]["targets"][0]["hard_blocks"],[])
        self.assertEqual(self.commit(p)["snapshot"]["revision"],2)

    def test_incomparable_relationship_reported(self):
        self.seed({"recipient":"audit"})
        self.seed({"purpose":"archive"},"归档报告使用PDF")
        p=self.preview();t=p["review"]["targets"][0]
        self.assertEqual(t["relationship_changes"][0]["before"],"unmapped")
        self.assertEqual(t["relationship_changes"][0]["after"],"incomparable")
        self.assertEqual(t["hard_blocks"],[])
        self.commit(p)
        state=self.app.store.get(self.target)
        at=state["attrs"]["records"][-1]["from"]
        r=self.app.select(vocabulary=ScopeVocabulary(extension()),topics=["reports"],at=at,contexts={"reports":{"audience":"audit","purpose":"archive"}},authorize=yes)
        self.assertEqual(r["claims"],[])
        self.assertEqual(len(r["conflicts"]),1)

    def test_stale_state_and_new_target_rejected(self):
        p=self.preview();self.seed({"purpose":"archive"})
        with self.assertRaises(Conflict):self.commit(p)
        p=self.preview();self.new_target()
        with self.assertRaises(Conflict):self.commit(p)
        self.assertEqual(self.counts(),[1,0])

    def test_stale_vocabulary_and_tampered_report_rejected(self):
        p=self.preview();q=deepcopy(p);q["review"]["targets"]=[]
        with self.assertRaises(Conflict):self.commit(q)
        s=deepcopy(BASE);s["reports"]["audience"]["values"]["staff"]=[]
        v=self.v.preview(s,reviewer="fixture",evidence="New value.",authorize=yes)
        self.v.commit(v,v["review_digest"],approved=True,authorize=yes)
        with self.assertRaises(Conflict):self.commit(p)
        self.assertEqual(self.counts(),[2,0])

    def test_denial_and_revocation(self):
        p=self.preview()
        with self.assertRaises(PermissionError):self.commit(p,approved=False)
        with self.assertRaises(PermissionError):self.commit(p,authorize=lambda:False)
        checks=iter([True,True,False])
        with self.assertRaises(PermissionError):self.commit(p,authorize=lambda:next(checks))
        self.assertEqual(self.counts(),[1,0])

    def test_audit_failure_rolls_back_vocabulary_and_head(self):
        p=self.preview();old=self.v.read(authorize=yes)
        event=self.v.store._event
        def fail(db,topic,payload,actor):
            if topic==IMPACT_TOPIC:raise RuntimeError("fixture failure")
            return event(db,topic,payload,actor)
        with patch.object(self.v.store,"_event",side_effect=fail):
            with self.assertRaises(RuntimeError):self.commit(p)
        self.assertEqual(self.v.read(authorize=yes),old)
        self.assertEqual(self.counts(),[1,0])

    def test_untracked_state_and_budget_fail_closed(self):
        with patch("synora.scope_vocabulary_impact.MAX_TARGETS",0):
            with self.assertRaises(Conflict):self.preview()
        with patch("synora.scope_vocabulary_impact.MAX_IMPACT_BYTES",1):
            with self.assertRaises(Conflict):self.preview()
        b=self.app.store.get(self.target)
        self.cap.update(self.target,b["revision"],attrs=EMPTY)
        with self.assertRaises(Conflict):self.preview()
        self.assertEqual(self.counts(),[1,0])

if __name__=="__main__":unittest.main()
