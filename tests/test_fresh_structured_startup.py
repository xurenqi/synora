"""Isolated fresh startup composition, no service launch or real grants."""
from pathlib import Path
import unittest
from unittest.mock import patch
import test_fresh_install_initialize as fixture
from synora.claim_proposal import _digest
from synora.chat_activation import Activation
from synora.chat_live import LiveChat
from synora.fresh_structured_startup import FreshStructuredHost
from synora.structured_startup import StructuredHost
from synora.model_setup import ModelSetup
from synora.store import Conflict
from synora.chat_worker import configure


class FreshStructuredStartupTests(unittest.TestCase):
    setUp = fixture.FreshInitializeTests.setUp
    review = fixture.FreshInitializeTests.review
    prepare = fixture.FreshInitializeTests.prepare
    read = fixture.FreshInitializeTests.read
    initialize = fixture.FreshInitializeTests.initialize

    def host_fixture(self, *, initialize=True):
        self.prepare()
        evidence = self.initialize() if initialize else None
        r = self.base
        self.live = LiveChat(self.chat.store, self.config, self.root / "ordinary.enabled")
        self.setup = ModelSetup.from_directory(r["model_setup_dir"])
        self.policy = {"identity": r["ai"], "intake": {"room": r["room"], "human": r["human"],
                    "target": r["target"], "after_chat_event": 0, "max_input_bytes": 8192,
                    "ttl_seconds": 3600, "max_pending": 8, "max_message_bytes": 2048},
                    "prompt_variant": "scope-v2",
                    "reply_grant": str(self.root / "synora-structured-reply.enabled"),
                    "review_grant": str(self.root / "synora-cognition-review.enabled"),
                    "native_release": str(self.root / "native.json")}
        self.release = {"contract": "fresh-structured-release-v1",
                        "initialization_sha256": evidence["initialization_sha256"] if evidence else "f"*64,
                        "host_policy_sha256": _digest(self.policy),
                        "config_fingerprint": Activation.fingerprint(self.config),
                        "ordinary_grant": str(self.live.grant)}
        self.host_path = Path("/etc/synora-test/host.json")
        self.release_path = Path("/etc/synora-test/release.json")

    def host(self):
        return FreshStructuredHost(self.chat, self.config, self.live, self.setup,
                                   self.host_path, self.release_path)

    def test_independent_binding_restart_and_revocation(self):
        self.host_fixture()
        owner = {"kind": "human", "id": self.base["human"]}
        with patch("synora.structured_startup.read_source_policy", return_value=self.policy), patch(
                "synora.fresh_structured_startup.read_source_policy", side_effect=lambda *a, **k: dict(self.release)), patch(
                "synora.structured_startup.grant_active", return_value=False):
            host = self.host()
            self.assertFalse(host.reply_authorize(owner, 1))
            self.assertFalse(host.review.allowed(owner))
            self.chat.send(self.base["room"], self.base["human"], "Synthetic", "new-message")
            again = self.host()
            self.assertEqual(host.queue.policy_hash, again.queue.policy_hash)
            with self.assertRaises(Conflict):
                StructuredHost(self.chat, self.config, self.live, self.setup, self.host_path)
            native_policy = {"owner": self.base["human"], "room": self.base["room"],
                "identity": self.base["ai"], "target": self.base["target"],
                "policy_hash": host.queue.policy_hash, "after_chat_event": 0,
                "expires": 2**31, "grant": str(self.root / "synora-independent-native.enabled")}
            router = configure(self.chat, self.config, allow_network=True, live=self.live)
            with patch("synora.independent_native_release.read_source_policy", return_value=native_policy), patch(
                    "synora.independent_native_release.grant_active", return_value=False):
                release = host.bind_worker(router)
                self.assertIs(router.structured_queue, host.queue)
                self.assertFalse(release.allowed(owner, 1))
                self.release["initialization_sha256"] = "f"*64
                self.assertFalse(host.release_valid())
                self.assertFalse(release.allowed(owner, 1))

    def test_missing_or_wrong_initialization_evidence(self):
        self.host_fixture(initialize=False)
        with patch("synora.structured_startup.read_source_policy", return_value=self.policy), patch(
                "synora.fresh_structured_startup.read_source_policy", return_value=self.release):
            with self.assertRaises(Conflict):
                self.host()

    def test_mismatched_release_or_migration_marker_rejected(self):
        self.host_fixture()
        with patch("synora.structured_startup.read_source_policy", return_value=self.policy), patch(
                "synora.fresh_structured_startup.read_source_policy", side_effect=lambda *a, **k: dict(self.release)):
            old = self.release["initialization_sha256"]
            self.release["initialization_sha256"] = "f"*64
            with self.assertRaises(Conflict):
                self.host()
            self.release["initialization_sha256"] = old
            with self.spaces._open(self.base["ai"]).transaction() as db:
                db.execute("CREATE TABLE chat_observation_intake_legacy_v1 (id INTEGER)")
            with self.assertRaises(Conflict):
                self.host()
