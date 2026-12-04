"""Only temporary new installations; no network, startup or grants."""
import tempfile
import unittest
from pathlib import Path

from synora.chat import Chat
from synora.cognition import CognitiveSpaces
from synora.fresh_base import provision_fresh_base
from synora.fresh_install_review import preview_fresh_install
from synora.scope_vocabulary_history import VocabularyHistory
from synora.scope_vocabulary_store import VocabularyStore
from synora.store import Conflict, Store


class FreshInstallReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "new"
        self.base = provision_fresh_base(self.root, human_name="Owner",
            ai_name="Test AI", room_name="Private", approved=True, authorize=lambda: True)
        self.chat = Chat(Store(self.base["chat_db"]))
        self.spaces = CognitiveSpaces(self.chat, self.base["private_root"])
        self.head = VocabularyHistory(self.base["ai"], {}).head()
        VocabularyStore(self.spaces, self.base["ai"]).initialize(
            {}, self.head, approved=True, authorize=lambda: True)

    def review(self, **overrides):
        opts = dict(human=self.base["human"], identity=self.base["ai"],
            room=self.base["room"], target=self.base["target"],
            expected_vocabulary_head=self.head, authorize=lambda: True)
        return preview_fresh_install(self.root, **{**opts, **overrides})

    def test_pristine_review_is_stable_and_not_authority(self):
        r = self.review()
        self.assertEqual(r, self.review())
        self.assertEqual(r["state"], "review_only")
        self.assertFalse(r["release_authorized"])
        self.assertEqual(r["chat_boundary"], 0)
        self.assertEqual(r["vocabulary_head_sha256"], self.head)
        self.assertEqual(len(r["review_digest"]), 64)
        with self.chat.store.transaction(write=False) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='chat_activation'").fetchone())

    def test_wrong_scope_or_vocabulary_rejected(self):
        with self.assertRaises(Conflict):
            self.review(target="a" * 32)
        with self.assertRaises(Conflict):
            self.review(expected_vocabulary_head="f" * 64)

    def test_historical_messages_rejected(self):
        self.chat.send(self.base["room"], self.base["human"], "Synthetic", "test")
        with self.assertRaises(Conflict):
            self.review()

    def test_extra_member_rejected(self):
        self.chat.member("Outsider")
        with self.assertRaises(Conflict):
            self.review()

    def test_legacy_schema_rejected(self):
        with self.spaces._open(self.base["ai"]).transaction() as db:
            db.execute("CREATE TABLE structured_cutover_v1 (id INTEGER)")
        with self.assertRaises(Conflict):
            self.review()

    def test_revoked_inspection_and_unsafe_path_rejected(self):
        with self.assertRaises(PermissionError):
            self.review(authorize=lambda: False)
        decisions = iter((True, False))
        with self.assertRaises(PermissionError):
            self.review(authorize=lambda: next(decisions))
        self.root.chmod(0o755)
        with self.assertRaises(PermissionError):
            self.review()
