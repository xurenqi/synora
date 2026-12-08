"""Regression checks against the frozen BGE model, real MA worker and SQLite."""

import json
import os
import tempfile
import unittest
import uuid

from rebuild import ma_advisor, ma_learning, ma_unified
from rebuild.chat import Chat


@unittest.skipUnless(
    os.getenv("SYNORA_MA_MODEL_CACHE"), "requires the frozen local BGE model"
)
class UnifiedEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.chat = Chat(tmp.name, [], independent_environment=True)
        self.owner = "owner"
        self.session = self.chat.create(self.owner)
        self.body = "我把备用钥匙收在绿色铁盒里。"
        self.query = "我以前说过“备用钥匙”吗？"
        self.source = self.turn(self.body)
        self.request = self.turn(self.query)

    def turn(self, prompt):
        tid = uuid.uuid4().hex
        with self.chat.store.transaction() as db:
            event = self.chat.store._event(
                db, "rebuild.chat.requested", {"turn": tid}, self.owner
            )
            db.execute(
                "INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?,?)",
                (tid, self.session, event, "DeepSeek", prompt, "收到。", "done", event),
            )
        return tid

    def proposal(self, visible=()):
        with self.chat.store.transaction(write=False) as db:
            snapshot = ma_unified.prepare(
                db, self.owner, self.request, self.query, 1000, visible, False
            )
        return ma_unified.propose(
            snapshot,
            self.owner,
            self.request,
            self.query,
            {"route": "A"},
            1000,
            visible,
        )

    def test_visible_proof_requires_actual_message(self):
        proposal = self.proposal([self.source])
        self.assertTrue(proposal["diagnostics"]["visible_hit"])
        with self.chat.store.transaction(write=False) as db:
            ma_unified.projection(
                db,
                self.owner,
                self.request,
                self.query,
                proposal,
                [
                    {"role": "system", "content": ""},
                    {"role": "user", "content": self.query},
                ],
            )
        self.assertFalse(proposal["diagnostics"]["sufficient"])

    def test_historical_source_and_explicit_feedback(self):
        proposal = self.proposal()
        self.assertEqual(proposal["candidates"][0]["ref"], self.source + ":user")
        with self.chat.store.transaction() as db:
            messages = [
                {"role": "system", "content": ""},
                {"role": "user", "content": self.query},
            ]
            projected = ma_unified.projection(
                db, self.owner, self.request, self.query, proposal, messages
            )
            self.assertEqual(projected[-1], messages[-1])
            self.assertIn(self.body, projected[-2]["content"])
            self.assertTrue(proposal["diagnostics"]["sufficient"])
            ma_learning.remember_offers(
                db, self.owner, self.request, self.query, proposal
            )
            ref = self.source + ":user"
            self.assertTrue(
                ma_learning.record_fact(db, self.owner, self.request, ref, 2)["changed"]
            )
            self.assertFalse(
                ma_learning.record_fact(db, self.owner, self.request, ref, 2)["changed"]
            )
            state = json.loads(
                db.execute(
                    "SELECT snapshot FROM rebuild_ma_index WHERE owner=?", (self.owner,)
                ).fetchone()[0]
            )
            self.assertEqual([r["id"] for r in state["confirmations"]], [ref])
            db.execute(
                "UPDATE rebuild_turns SET prompt=? WHERE id=?",
                ("另一版本", self.source),
            )
            self.assertEqual(
                ma_advisor.previews(db, self.owner, self.request, proposal), []
            )
            self.assertEqual(
                ma_learning.fact_history(db, self.owner, [{"id": ref}]), {}
            )

    def test_verbatim_reply_requires_live_version(self):
        payload = {
            "ma_joint_context": True,
            "ma_visible_versions": {self.source: ma_advisor._digest(self.body)},
        }
        with self.chat.store.transaction() as db:

            def answer():
                return ma_unified.verified_reply(
                    db, self.owner, self.request, self.query, payload, {}
                )

            self.assertIn("说过。", answer())
            db.execute(
                "UPDATE rebuild_turns SET prompt=? WHERE id=?",
                ("新版也提到备用钥匙", self.source),
            )
            self.assertIn("无法确认", answer())
