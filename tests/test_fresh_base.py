"""Fresh provisioning regression; temporary databases, no real credentials or network."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from synora.chat import Chat
from synora.store import Store, Conflict
from synora.cognition import CognitiveSpaces
from synora.claim_application import EMPTY, KIND
from synora.fresh_base import provision_fresh_base
from synora.model_setup import ModelSetup
from synora.scope_vocabulary_store import VocabularyStore
from synora.scope_vocabulary_history import VocabularyHistory
from synora.chat_activation import Activation, CONSUMER
from synora.events import EventConsumer
from synora.chat_live import LiveChat
from synora.structured_startup import StructuredHost


class FreshBaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "new"

    def prepare(self, **overrides):
        opts = dict(human_name="Test owner", ai_name="Test AI",
                    room_name="Private test", approved=True, authorize=lambda: True)
        return provision_fresh_base(self.root, **{**opts, **overrides})

    def test_new_base_empty_private_and_inactive(self):
        r = self.prepare()
        self.assertEqual(r["state"], "prepared_not_activated")
        self.assertFalse(r["release_authorized"])
        self.assertFalse(r["vocabulary_initialized"])
        chat = Chat(Store(r["chat_db"]))
        members = {m["id"]: m for m in chat.members(r["room"], r["human"])}
        self.assertEqual(set(members), {r["human"], r["ai"]})
        self.assertEqual(members[r["human"]]["is_owner"], 1)
        self.assertEqual(members[r["ai"]]["kind"], "ai")
        self.assertEqual(chat.history(r["room"], r["human"]), [])
        outsider = chat.member("Outside test")
        with self.assertRaises(PermissionError):
            chat.history(r["room"], outsider)
        spaces = CognitiveSpaces(chat, r["private_root"])
        capability = spaces.bind(r["ai"], "read-only")
        block = capability.get(r["target"])
        self.assertEqual((block["kind"], block["revision"], block["attrs"]),
                         (KIND, 1, EMPTY))
        with self.assertRaises(PermissionError):
            capability.create(KIND)
        setup = ModelSetup.from_directory(r["model_setup_dir"])
        self.assertTrue(setup.authorized({"kind": "human", "id": r["human"]}))
        self.assertFalse(setup.authorized({"kind": "human", "id": outsider}))
        self.assertFalse(setup.status()["configured"])
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)
        self.assertEqual(Path(r["chat_db"]).stat().st_mode & 0o777, 0o600)
        with chat.store.transaction(write=False) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='chat_activation'").fetchone())
        with self.assertRaises(Conflict):
            VocabularyStore(spaces, r["ai"]).read(authorize=lambda: True)

    def test_no_permission_and_invalid_input_do_not_create_directory(self):
        for args in ({"approved": False}, {"authorize": lambda: False},
                     {"authorize": None}):
            with self.assertRaises(PermissionError):
                self.prepare(**args)
            self.assertFalse(self.root.exists())
        with self.assertRaises(ValueError):
            self.prepare(human_name="")
        self.assertFalse(self.root.exists())

    def test_existing_directory_or_symlink_never_overwritten(self):
        self.root.mkdir()
        sentinel = self.root / "existing"
        sentinel.write_text("preserve", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "preserve")
        self.assertEqual(list(self.root.iterdir()), [sentinel])
        other = self.root.parent / "link"
        other.symlink_to(self.root, target_is_directory=True)
        self.root = other
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "preserve")

    def test_ordinary_initialization_is_not_structured_release(self):
        r = self.prepare()
        chat = Chat(Store(r["chat_db"]))
        spaces = CognitiveSpaces(chat, r["private_root"])
        vocabulary = VocabularyStore(spaces, r["ai"])
        spec = {}
        digest = VocabularyHistory(r["ai"], spec).head()
        with self.assertRaises(PermissionError):
            vocabulary.initialize(spec, digest, approved=False, authorize=lambda: True)
        vocabulary.initialize(spec, digest, approved=True, authorize=lambda: True)
        config = {"providers": {"fixture": {"kind": "shared", "socket": str(self.root / "not-running.sock"),
                                             "model": "synthetic", "max_tokens": 64}},
                  "bindings": {r["ai"]: "fixture"},
                  "cognition": {"root": r["private_root"], "rooms": {}}}
        live = LiveChat(chat.store, config, self.root / "absent-grant")
        consumer = EventConsumer(chat.store, CONSUMER)
        activation = Activation(chat.store)
        self.assertTrue(activation.initialize(consumer, config)["created"])
        self.assertFalse(activation.initialize(consumer, config)["created"])
        self.assertFalse(live.member_ready(r["ai"]))
        setup = ModelSetup.from_directory(r["model_setup_dir"])
        policy = {"identity": r["ai"], "intake": {"room": r["room"], "human": r["human"],
                    "target": r["target"], "after_chat_event": 0, "max_input_bytes": 8192,
                    "ttl_seconds": 3600, "max_pending": 8, "max_message_bytes": 2048},
                  "prompt_variant": "v1",
                  "reply_grant": str(self.root / "synora-structured-reply.enabled"),
                  "review_grant": str(self.root / "synora-cognition-review.enabled"),
                  "native_release": str(self.root / "unused.json")}
        # Only synthetic protected-policy reading is substituted. No release
        # receipt is fabricated; actual startup must reject the new database.
        with patch("synora.structured_startup.load_host", return_value=policy):
            with self.assertRaisesRegex(Conflict, "reviewed staged cutover required"):
                StructuredHost(chat, config, live, setup, self.root / "unused-host.json")
        self.assertEqual(spaces.bind(r["ai"], "read-only").get(r["target"])["revision"], 1)

    def test_fresh_database_review_and_reopen_lookup(self):
        # Pure offline component integration. No StructuredHost, service,
        # release receipt, production grants or real provider invocation.
        import json
        from synora.chat_choices import ChatChoices
        from synora.claim_chat_intake import ClaimChatIntake
        from synora.structured_chat_context import BoundClaimLookup
        from test_claim_native_application import response
        r = self.prepare()
        human, ai, room = r["human"], r["ai"], r["room"]
        owner = {"kind": "human", "id": human}
        allow = lambda: True  # Synthetic reviewer only.
        chat = Chat(Store(r["chat_db"]))
        spaces = CognitiveSpaces(chat, r["private_root"])
        vocabulary = VocabularyStore(spaces, ai)
        spec = {"reports": {}}
        vocabulary.initialize(spec, VocabularyHistory(ai, spec).head(),
                              approved=True, authorize=allow)
        policy = {"room": room, "human": human, "after_chat_event": 0,
                  "target": r["target"], "max_input_bytes": 8192,
                  "ttl_seconds": 3600, "max_pending": 8, "max_message_bytes": 2048}
        choice_policy = {"room": room, "human": human, "after_chat_event": 0,
                         "principals": ["mock"]}
        def open_queue():
            new_chat = Chat(Store(r["chat_db"]))
            new_spaces = CognitiveSpaces(new_chat, r["private_root"])
            choices = ChatChoices(new_chat, choice_policy, ai)
            queue = ClaimChatIntake(new_chat, new_spaces, policy, choices=choices,
                                   vocabulary=VocabularyStore(new_spaces, ai))
            return new_chat, choices, queue
        chat, choices, queue = open_queue()
        def event_for(message):
            return next(e["seq"] for e in chat.store.events()
                        if e["topic"] == "chat.message"
                        and e["payload"]["message_seq"] == message["seq"])
        self.assertIsNone(queue.next_review())
        first = chat.send(room, human, "以后报告使用CSV。", "fresh-source", target=ai)
        event = event_for(first)
        choices.select(room, human, first["seq"])
        self.assertEqual(queue.capture_selected()["status"], "pending")
        self.assertEqual(queue.drain_one()["status"], "admitted")
        self.assertEqual(queue.next_review()["input"]["claims"], [])
        calls = []
        def synthetic(payload):
            calls.append(payload)
            data = json.loads(payload["messages"][1]["content"])
            return response([{"op": "add", "claim": {
                "key": "format", "topic": "reports", "text": "报告使用CSV。",
                "epistemic": "stated", "conditions": [], "from": data["at"], "until": ""}}])
        with self.assertRaises(PermissionError):
            queue.infer_native(event, synthetic, authorize=lambda: False)
        self.assertEqual(calls, [])
        self.assertEqual(queue.infer_native(event, synthetic, authorize=allow)["status"], "done")
        chat, choices, queue = open_queue()
        self.assertEqual(queue.infer_native(event, synthetic, authorize=allow)["status"], "cached")
        self.assertEqual(len(calls), 1)
        preview = queue.preview_native(event)
        with self.assertRaises(PermissionError):
            queue.apply_native(event, preview["vocabulary_review_digest"], approved=False)
        self.assertEqual(spaces.bind(ai, "read-only").get(r["target"])["revision"], 1)
        committed = queue.apply_native(event, preview["vocabulary_review_digest"], approved=True)
        self.assertEqual(committed["status"], "applied")
        self.assertEqual(queue.publish_outcomes(), 1)
        chat, choices, queue = open_queue()
        self.assertEqual(queue.native_status(event)["terminal"], "applied")
        with self.assertRaises(PermissionError):
            queue.infer_native(event, synthetic, authorize=allow)
        self.assertEqual(len(calls), 1)
        self.assertEqual(queue.apply_native(event, preview["vocabulary_review_digest"], approved=True),
                         committed)
        denied = chat.send(room, human, "报告格式？", "fresh-denied", target=ai)
        with self.assertRaises(PermissionError):
            BoundClaimLookup(queue, event_for(denied), identity=owner, authorize=allow)
        question = chat.send(room, human, "报告格式是什么？", "fresh-lookup", target=ai,
                             context_choice=lambda db, seq, replay: choices.record_context(
                                 db, room, human, ai, seq, replay))
        lookup = BoundClaimLookup(queue, event_for(question), identity=owner, authorize=allow)
        prepared = lookup.prepare()
        self.assertEqual(prepared["catalog"][0]["key"], "format")
        raw = json.dumps({"lookup": [{"key": prepared["catalog"][0]["id"], "scope": []}]})
        resolved = lookup.resolve(raw, expected_request_sha256=prepared["request_sha256"])
        self.assertEqual(resolved["projection"][0]["projection"]["claims"][0]["text"], "报告使用CSV。")
        self.assertEqual(len(chat.history(room, human)), 3)
        self.assertFalse(ModelSetup.from_directory(r["model_setup_dir"]).status()["configured"])
        self.assertEqual(len(calls), 1)
