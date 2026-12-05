import json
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


    def test_inferred_states_evolve_and_preserve_original_observation(self):
        from rebuild import feedback
        owner="owner"
        sid=self.chat.create(owner)
        configured=[{"name":"环境","source":"simulated","properties":{"温度":18},"body":""}]
        self.chat.states.write(owner,configured,0)
        first=uuid.uuid4().hex
        second=uuid.uuid4().hex
        third=uuid.uuid4().hex
        self.chat.send(owner,sid,first,"a","First observation")
        self.a.answer=json.dumps({"note":"A interprets evidence","internal_state":{"properties":{"好奇":0.6},"body":"tentative"}},ensure_ascii=False)
        a=self.chat.reflect(owner,sid,first,"a")
        self.assertEqual(a["note"]["internal_state"]["properties"]["好奇"],0.6)
        self.assertEqual(len(self.a.requests),2)
        self.assertEqual(len(self.b.requests),0)
        self.chat.send(owner,sid,second,"b","New observation")
        self.assertTrue(any('"好奇":0.6' in m["content"] for m in self.b.requests[-1]))
        self.b.answer=json.dumps({"note":"B disagrees","internal_state":{"properties":{"注意力":"focused"},"body":"new"}},ensure_ascii=False)
        self.chat.reflect(owner,sid,second,"b")
        self.a.answer=json.dumps({"note":"A updated","internal_state":{"properties":{"好奇":0.2},"body":"revised"}},ensure_ascii=False)
        self.chat.reflect(owner,sid,second,"a")
        data=json.loads(self.a.requests[-1][-1]["content"])
        self.assertEqual(data["inferred_state_at_observation"][0]["properties"]["好奇"],0.6)
        self.assertTrue(any(n["provider"]=="b" for n in data["previous_interpretations"]))
        self.chat.send(owner,sid,third,"a","Next")
        shared=next(m["content"] for m in self.a.requests[-1] if m["content"].startswith("Shared model interpretation"))
        self.assertIn('"好奇":0.2',shared)
        self.assertIn('"注意力":"focused"',shared)
        self.assertEqual(self.chat.states.read(owner)["blocks"],configured)
        reopened=Chat(self.root,[self.a,self.b])
        with reopened.store.transaction(write=False) as db:
            self.assertEqual(len(feedback.perspectives(db,owner)),2)
            self.assertEqual(feedback.perspectives(db,"other"),[])
        self.assertEqual(reopened.reflect(owner,sid,first,"a"),a)
        self.assertEqual(len(self.a.requests),4)

    def test_omitted_or_invalid_state_preserves_latest_valid_state(self):
        from rebuild import feedback
        sid=self.chat.create("owner")
        turns=[uuid.uuid4().hex for _ in range(4)]
        for rid in turns:
            self.chat.send("owner",sid,rid,"b","observe")
        def state(value):
            return json.dumps({"note":"interpretation","internal_state":{"properties":{"focus":value},"body":""}})
        self.a.answer=state(0.8)
        self.chat.reflect("owner",sid,turns[1],"a")
        self.a.answer=state(0.1)
        self.chat.reflect("owner",sid,turns[0],"a")
        self.a.answer=json.dumps({"note":"valid note","internal_state":{"properties":{"focus":{"invalid":1}},"body":""}})
        self.assertEqual(self.chat.reflect("owner",sid,turns[2],"a")["note"]["body"],"valid note")
        self.a.answer=json.dumps({"note":"no new state"})
        self.chat.reflect("owner",sid,turns[3],"a")
        with self.chat.store.transaction(write=False) as db:
            n=feedback.perspectives(db,"owner")[0]
            self.assertEqual(n["body"],"no new state")
            self.assertEqual(n["internal_state"]["properties"]["focus"],0.8)
            self.assertEqual(n["internal_state"]["turn"],turns[1])
