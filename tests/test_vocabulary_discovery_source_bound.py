"""Source-bound discovery impact approval, synthetic transport only."""
import json
import unittest
from copy import deepcopy
from unittest.mock import patch
import test_vocabulary_discovery as fixture
from synora.vocabulary_discovery import VocabularyDiscovery,SLOT
from synora.vocabulary_discovery_compact import NAME as COMPACT_NAME
from synora.claim_application import KIND,EMPTY
from synora.claim_native_application import NativeApplication,SLOT as NATIVE_SLOT
from synora.claim_vocabulary_review import VocabularyNativeReview
from synora.scope_vocabulary_store import VocabularyStore,TOPIC
from synora.scope_vocabulary_impact import IMPACT_TOPIC
from synora.claim_proposal import _digest
from synora.store import Conflict,encode

yes=fixture.yes

class SourceBoundImpactTests(unittest.TestCase):
    open=fixture.DiscoveryTests.open
    admit=fixture.DiscoveryTests.admit
    infer=fixture.DiscoveryTests.infer
    unknown=fixture.DiscoveryTests.unknown
    discover=fixture.DiscoveryTests.discover
    preview=fixture.DiscoveryTests.preview
    apply=fixture.DiscoveryTests.apply
    extend=fixture.DiscoveryTests.extend
    extend_preview=fixture.DiscoveryTests.extend_preview
    call_result=fixture.DiscoveryTests.call_result
    def setUp(self):fixture.DiscoveryTests.setUp(self)

    def prepare(self,adapter=None):
        d=adapter or self.d;s=self.unknown()
        if adapter is None:
            result=self.discover(s,[fixture.item()])
        else:
            def complete(p):
                data=json.loads(p["messages"][1]["content"])
                pair=data["unknown"][0]
                target=next(x["target"] for x in pair["alias_targets"] if x["canonical_dimension"]=="audience")
                raw=fixture.reply([])
                fn=raw["choices"][0]["message"]["tool_calls"][0]["function"]
                fn["name"]=COMPACT_NAME
                fn["arguments"]=encode({"items":[{"pair":pair["pair"],"kind":"alias","target":target,
                    "quote":"收件人指受众","rationale":"明确同义"}]})
                return raw
            result=d.infer(s,complete,authorize=yes)
        self.assertEqual(result["status"],"candidate")
        p=d.impact_preview(s,reviewer="fixture reviewer",evidence="明确同义。",authorize=yes)
        return s,p

    def submit(self,s,p,d=None,**kw):
        return (d or self.d).commit_impact(s,p,p["review_digest"],approved=kw.get("approved",True),authorize=kw.get("authorize",yes))

    def state(self):
        with self.d.store.transaction(write=False) as db:
            counts=[db.execute("select count(*) from events where topic=?",(t,)).fetchone()[0]
                    for t in (TOPIC,IMPACT_TOPIC)]
        return (self.v.read(authorize=yes),self.cap.get(self.target),counts)

    def audit(self,seq):
        with self.d.store.transaction(write=False) as db:
            return json.loads(db.execute("select payload from events where seq=? and topic=?",(seq,IMPACT_TOPIC)).fetchone()[0])

    def mutate_call(self,slot,change):
        with self.d.store.transaction() as db:
            row=db.execute("select event_seq,result from model_calls where slot=?",(slot,)).fetchone()
            value=json.loads(row["result"])
            payload=json.loads(value["text"]);change(payload);value["text"]=encode(payload)
            db.execute("update model_calls set result=? where event_seq=? and slot=?",(encode(value),row["event_seq"],slot))

    def test_commit_source_binding_and_historical_audit(self):
        s,p=self.prepare();source=self.d.candidate(s,authorize=yes)
        native=self.call_result(s)
        r=self.submit(s,p)
        audit=self.audit(r["impact_event"])
        self.assertEqual(audit["review"],p["review"])
        self.assertEqual(audit["review_digest"],p["review_digest"])
        self.assertEqual(audit["verified_discovery"]["discovery_result_sha256"],source["result_sha256"])
        self.assertEqual(audit["verified_discovery"]["source_event"],s)
        self.assertEqual(audit["verified_discovery"]["contract"],"discovery-source-bound-v1")
        self.assertEqual(audit["verified_discovery"]["wire_contract"],self.d.binding.envelope_contract)
        self.assertEqual(self.call_result(s),native)
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        after=self.state()
        with self.assertRaises(Conflict):self.submit(s,p)
        self.assertEqual(self.state(),after)
        claim=self.apply(s,self.preview(s))
        self.assertEqual(claim["revision"],2)
        spec=deepcopy(self.v.read(authorize=yes)["snapshot"]["spec"])
        spec["reports"]["audience"]["values"]["staff"]=[]
        later=self.v.preview(spec,reviewer="fixture",evidence="独立新值",authorize=yes)
        self.v.commit(later,later["review_digest"],approved=True,authorize=yes)
        reopened=VocabularyStore(self.spaces,self.ai)
        h=reopened.read(authorize=yes)
        self.assertEqual(h["snapshot"]["revision"],3)
        self.assertEqual(h["history"][1],r["snapshot"])
        self.assertEqual(self.audit(r["impact_event"]),audit)
        with self.d.store.transaction(write=False) as db:
            self.assertEqual(db.execute("select count(*) from model_calls").fetchone()[0],2)

    def test_changed_valid_discovery_result_rejected(self):
        s,p=self.prepare();before=self.state()
        self.mutate_call(SLOT,lambda x:x["items"][0].update(rationale="另一条仍合法的理由"))
        self.assertNotEqual(self.d.candidate(s,authorize=yes)["result_sha256"],
            json.loads(p["review"]["proposal"]["snapshot"]["change"]["evidence"])["discovery_result_sha256"])
        with self.assertRaises(Conflict):self.submit(s,p)
        self.assertEqual(self.state(),before)

    def test_discovery_fingerprint_mismatch_rejected(self):
        s,p=self.prepare();before=self.state()
        with self.d.store.transaction() as db:db.execute("update model_calls set fingerprint='wrong' where slot=?",(SLOT,))
        with self.assertRaises(Conflict):self.submit(s,p)
        self.assertEqual(self.state(),before)

    def test_native_result_changed_rejected(self):
        s,p=self.prepare();before=self.state()
        self.mutate_call(NATIVE_SLOT,lambda x:x["proposal"]["edits"][0]["claim"].update(text="报告改用PDF"))
        with self.assertRaises(Conflict):self.submit(s,p)
        self.assertEqual(self.state(),before)

    def test_revoked_admission_rejected(self):
        s,p=self.prepare();self.app.revoke(s,authorize=yes);before=self.state()
        with self.assertRaises(Conflict):self.submit(s,p)
        self.assertEqual(self.state(),before)

    def test_stale_vocabulary_rejected(self):
        s,p=self.prepare()
        spec=deepcopy(self.v.read(authorize=yes)["snapshot"]["spec"])
        spec["reports"]["audience"]["values"]["staff"]=[]
        q=self.v.preview(spec,reviewer="fixture",evidence="独立新值",authorize=yes)
        self.v.commit(q,q["review_digest"],approved=True,authorize=yes)
        before=self.state()
        with self.assertRaises(Conflict):self.submit(s,p)
        self.assertEqual(self.state(),before)

    def test_new_target_changes_impact_rejected(self):
        s,p=self.prepare()
        self.cap.create(KIND,"",EMPTY)
        before=self.state()
        with self.assertRaises(Conflict):self.submit(s,p)
        self.assertEqual(self.state(),before)

    def test_wrong_source_digest_or_denied_authority(self):
        s,p=self.prepare();before=self.state()
        with self.assertRaises(Conflict):self.submit(s+1,p)
        with self.assertRaises(Conflict):self.d.commit_impact(s,p,"wrong",approved=True,authorize=yes)
        with self.assertRaises(PermissionError):self.submit(s,p,approved=False)
        with self.assertRaises(PermissionError):self.submit(s,p,authorize=lambda:False)
        checks=iter([True,True,False])
        with self.assertRaises(PermissionError):self.submit(s,p,authorize=lambda:next(checks))
        self.assertEqual(self.state(),before)

    def test_audit_failure_rolls_back(self):
        s,p=self.prepare();before=self.state();event=self.d.impact.store._event
        def fail(db,topic,payload,actor):
            if topic==IMPACT_TOPIC:raise RuntimeError("fixture audit failure")
            return event(db,topic,payload,actor)
        with patch.object(self.d.impact.store,"_event",side_effect=fail):
            with self.assertRaises(RuntimeError):self.submit(s,p)
        self.assertEqual(self.state(),before)
        self.assertEqual(self.submit(s,p)["snapshot"]["revision"],2)

    def test_compact_source_bound_commit(self):
        d=VocabularyDiscovery(self.review,wire_variant="compact-v1")
        s,p=self.prepare(d)
        with self.assertRaises(Conflict):self.submit(s,p,self.d)
        r=self.submit(s,p,d)
        self.assertEqual(self.audit(r["impact_event"])["verified_discovery"]["wire_contract"],d.binding.envelope_contract)
        self.assertEqual(self.apply(s,self.preview(s))["revision"],2)

if __name__=="__main__":unittest.main()
