import json
import unittest
import tempfile
from pathlib import Path
from synora.chat import Chat
from synora.cognition import CognitiveSpaces
from synora.feedback import FeedbackWorker
from synora.observation_admission import ObservationAdmission
from synora.private_chat import PrivateChat
from synora.runtime import Reply
from synora.store import Store
from synora.cognition_quality import audit

class Provider:
    model="fixture";max_tokens=128;name="fixture"
    def __init__(self):self.reference=None;self.calls=0
    async def complete(self,messages):
        self.calls+=1
        src=json.loads(messages[-1]["content"])["blocks"][1]
        return Reply(json.dumps({"body":src["body"],"attrs":{"observation_ref":self.reference or src["id"]}}),{})

class QualityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        root=Path(t.name);chat=Chat(Store(root/"chat.db"))
        ai=chat.member("AI","ai")
        spaces=CognitiveSpaces(chat,root/"private");spaces.provision(ai)
        self.cap=spaces.bind(ai,"operator",writable=True)
        self.target=self.cap.create("state","initial")
        self.one=spaces.record_evidence(ai,"observation","PRIVATE_FIRST",source="sensor")
        self.two=spaces.record_evidence(ai,"observation","PRIVATE_SECOND",source="sensor")
        self.provider=Provider()
        private=PrivateChat(chat,{ai:"fixture"},{"fixture":self.provider},{"root":str(root/"private"),"rooms":{}})
        self.worker=FeedbackWorker(private,{"identity":ai,"principals":{"p":"fixture"},"targets":[self.target["id"]],"reads":[self.one["id"],self.two["id"]]})
        self.admission=ObservationAdmission(self.worker,{"after_event":0,"sources":["sensor"],"target":self.target["id"],"principals":["p"],"max_input_bytes":4096,"max_output_tokens":128})
        self.path=self.worker.experiment.store.path
    async def apply(self,block):
        seq=next(e["seq"] for e in self.cap.events() if e["topic"]=="block.changed" and e["payload"]["id"]==block["id"])
        self.assertEqual(self.admission.admit(seq)["status"],"admitted")
        for _ in range(20):
            if await self.worker.poll() is None:return
        self.fail("undrained")
    def read(self,**kwargs):return audit(self.path,self.target["id"],**kwargs)
    async def test_valid_lineage_and_stale_model_reference(self):
        await self.apply(self.one)
        self.provider.reference=self.one["id"]
        await self.apply(self.two)
        before=self.path.read_bytes()
        r=self.read()
        self.assertEqual(r["current_revision"],3)
        self.assertEqual(r["signals"],{"model_reference_differs_from_admission":1})
        self.assertEqual([x["lineage"] for x in r["revisions"]],["not_linked","observation_linked","observation_linked"])
        self.assertEqual(r["revisions"][-1]["model_reference"],"different_observation")
        self.assertEqual(r["semantic_quality"],"not_evaluated")
        self.assertNotIn("PRIVATE_",json.dumps(r))
        self.assertNotIn(self.one["id"],json.dumps(r))
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(self.provider.calls,2)
    async def test_truncation_is_explicit_and_predecessor_is_checked(self):
        await self.apply(self.one);await self.apply(self.two)
        r=self.read(limit=1)
        self.assertTrue(r["history_truncated"])
        self.assertEqual(r["reviewed_revisions"],1)
        self.assertEqual(r["revisions"][0]["revision"],3)
        self.assertEqual(r["signals"],{})
    async def test_mismatched_evidence_snapshot_is_reported(self):
        await self.apply(self.one)
        with self.worker.experiment.store.transaction() as db:
            db.execute("UPDATE blocks SET body='tampered' WHERE id=?",(self.one["id"],))
        r=self.read()
        self.assertEqual(r["revisions"][-1]["lineage"],"observation_mismatch")
        self.assertIn("observation_lineage_mismatch",r["signals"])
    async def test_identical_revision_and_unlinked_change_are_review_signals(self):
        self.cap.update(self.target["id"],1,body="initial")
        r=self.read()
        self.assertEqual(r["signals"],{"identical_content_revision":1,"model_revision_without_experiment_receipt":1})
    async def test_current_snapshot_mismatch(self):
        with self.worker.experiment.store.transaction() as db:
            db.execute("UPDATE blocks SET body='different' WHERE id=?",(self.target["id"],))
        self.assertIn("current_snapshot_mismatch",self.read()["signals"])
    async def test_missing_database_and_evidence_target_rejected(self):
        p=self.path.parent/"missing.sqlite3"
        with self.assertRaises(FileNotFoundError):audit(p,self.target["id"])
        self.assertFalse(p.exists())
        with self.assertRaises(ValueError):audit(self.path,self.one["id"])
        with self.assertRaises(ValueError):self.read(limit=0)
