import tempfile
import unittest
import uuid

from rebuild.chat import Chat
from synora.runtime import Reply


class Capture:
    model = "test"
    def __init__(self, name, answer):
        self.name = name
        self.answer = answer
        self.requests = []
    async def complete(self, messages):
        self.requests.append(messages)
        return Reply(self.answer, {})


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.a = Capture("a", "first model")
        self.b = Capture("b", "interpretation: tentative")
        self.chat = Chat(self.root, [self.a, self.b])

    def test_cross_model_feedback_and_reopen(self):
        sid = self.chat.create("owner")
        rid = uuid.uuid4().hex
        self.chat.layers.write("owner", "L2", "owner note", 0)
        self.chat.send("owner", sid, rid, "a", "observed message")
        self.assertEqual(len(self.b.requests), 0)
        outcome = self.chat.reflect("owner", sid, rid, "b")
        self.assertEqual(outcome["state"], "done")
        self.assertEqual(outcome["note"]["provider"], "b")
        self.assertIn("observed message", self.b.requests[0][-1]["content"])
        reopened = Chat(self.root, [self.a, self.b])
        self.assertEqual(reopened.reflect("owner", sid, rid, "b"), outcome)
        self.assertEqual(len(self.b.requests), 1)
        sid2 = reopened.create("owner")
        reopened.send("owner", sid2, uuid.uuid4().hex, "a", "next")
        request = self.a.requests[-1]
        self.assertTrue(any("interpretation: tentative" in m["content"] for m in request))
        self.assertTrue(any("owner note" in m["content"] for m in request))
        self.assertEqual(reopened.layers.read("owner")["L2"]["body"], "owner note")
        with self.assertRaises(KeyError):
            reopened.reflect("other", sid, rid, "b")
        sid3 = reopened.create("other")
        reopened.send("other", sid3, uuid.uuid4().hex, "a", "private")
        self.assertFalse(any("interpretation: tentative" in m["content"] for m in self.a.requests[-1]))
        self.assertEqual(len(self.b.requests), 1)

    def test_invalid_feedback_not_injected_or_repeated(self):
        sid = self.chat.create("owner")
        rid = uuid.uuid4().hex
        self.chat.send("owner", sid, rid, "a", "observe")
        self.b.answer = "x" * 1201
        result = self.chat.reflect("owner", sid, rid, "b")
        self.assertEqual(result, {"state": "invalid", "note": None})
        self.assertEqual(self.chat.reflect("owner", sid, rid, "b"), result)
        self.assertEqual(len(self.b.requests), 1)
        self.chat.send("owner", sid, uuid.uuid4().hex, "a", "next")
        self.assertFalse(any("Shared model interpretation" in m["content"] for m in self.a.requests[-1]))


    def test_two_perspectives_revise_without_erasing_other_or_newer_evidence(self):
        from rebuild import feedback
        sid = self.chat.create("owner")
        first = uuid.uuid4().hex
        second = uuid.uuid4().hex
        third = uuid.uuid4().hex
        self.chat.send("owner", sid, first, "a", "Initial hypothesis")
        self.a.answer = "A: initial judgment"
        self.chat.reflect("owner", sid, first, "a")
        self.chat.send("owner", sid, second, "b", "New evidence contradicts hypothesis")
        self.b.answer = "B: uncertain, evidence contradicts A"
        self.chat.reflect("owner", sid, second, "b")
        self.assertIn("A: initial judgment", self.b.requests[-1][-1]["content"])
        self.a.answer = "A: revised after reading B"
        self.chat.reflect("owner", sid, second, "a")
        self.assertIn("B: uncertain", self.a.requests[-1][-1]["content"])
        self.b.answer = "B: older evidence inspected late"
        self.chat.reflect("owner", sid, first, "b")
        with self.chat.store.transaction(write=False) as db:
            state = {n["provider"]: n for n in feedback.perspectives(db, "owner")}
            self.assertEqual(state["a"]["body"], "A: revised after reading B")
            self.assertEqual(state["b"]["body"], "B: uncertain, evidence contradicts A")
            self.assertEqual(state["b"]["turn"], second)
            self.assertEqual(feedback.perspectives(db, "other"), [])
        self.chat.send("owner", sid, third, "a", "Next question")
        messages = self.a.requests[-1]
        shared = next(m["content"] for m in messages if m["content"].startswith("Shared model interpretation"))
        self.assertIn("A: revised after reading B", shared)
        self.assertIn("B: uncertain", shared)
        self.assertNotIn("older evidence inspected late", shared)
        self.assertIn(second, shared)
