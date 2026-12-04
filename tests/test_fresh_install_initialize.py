"""Temporary fresh data only; protected decision reader is synthetic."""
from pathlib import Path
import unittest
from unittest.mock import patch
import test_fresh_install_review as fixture

from synora.chat_activation import Activation, CONSUMER
from synora.events import EventConsumer
from synora.fresh_install_initialize import initialize_fresh_chat
from synora.store import Conflict


class FreshInitializeTests(unittest.TestCase):
    setUp = fixture.FreshInstallReviewTests.setUp
    review = fixture.FreshInstallReviewTests.review

    def prepare(self):
        r = self.base
        self.config = {"providers": {"fixture": {"kind": "shared",
            "socket": str(self.root / "gateway" / "provider.sock"),
            "model": "synthetic", "max_tokens": 64}},
            "bindings": {r["ai"]: "fixture"},
            "cognition": {"root": r["private_root"], "rooms": {}}}
        self.decision = {"contract": "fresh-initialize-v1", "root": str(self.root),
            "human": r["human"], "identity": r["ai"], "room": r["room"],
            "target": r["target"], "vocabulary_head": self.head,
            "review_digest": self.review()["review_digest"],
            "config_fingerprint": Activation.fingerprint(self.config)}
        self.decision_path = Path("/etc/synora-test/decision.json")
        self.config_path = Path("/etc/synora-test/config.json")

    def read(self, path, *, protected):
        self.assertTrue(protected)
        return self.decision if path == self.decision_path else self.config

    def initialize(self):
        with patch("synora.fresh_install_initialize.read_source_policy", side_effect=self.read):
            return initialize_fresh_chat(self.root, decision_path=self.decision_path,
                                        config_path=self.config_path)

    def test_exact_decision_initializes_once_without_release(self):
        self.prepare()
        result = self.initialize()
        self.assertEqual(result["state"], "ordinary_initialized_not_released")
        self.assertFalse(result["release_authorized"])
        self.assertEqual(Activation(self.chat.store).require(
            EventConsumer(self.chat.store, CONSUMER), self.config), {"baseline": 0, "cursor": 0})
        with self.assertRaises(Conflict):
            self.initialize()
        with self.spaces._open(self.base["ai"]).transaction(write=False) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='structured_cutover_v1'").fetchone())

    def test_wrong_approval_or_config_never_initializes(self):
        self.prepare()
        self.decision["review_digest"] = "f" * 64
        with self.assertRaises(Conflict):
            self.initialize()
        self.prepare()
        self.config["providers"]["fixture"]["max_tokens"] = 128
        with self.assertRaises(Conflict):
            self.initialize()
        with self.chat.store.transaction(write=False) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='chat_activation'").fetchone())

    def test_existing_message_prevents_initialization(self):
        self.prepare()
        self.chat.send(self.base["room"], self.base["human"], "Synthetic", "fresh-test")
        with self.assertRaises(Conflict):
            self.initialize()
        with self.chat.store.transaction(write=False) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='chat_activation'").fetchone())
