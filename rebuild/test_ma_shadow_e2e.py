"""Checkout-only end-to-end MA shadow tests with in-process stub models."""
import json
import shutil
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

from rebuild import ace, ma_advisor, observe
from rebuild.chat import Chat
from synora.runtime import Reply


class Recorder:
    name = "dialogue-model"
    model = "test"

    def __init__(self):
        self.requests = []
        self.outputs = []

    async def complete(self, messages):
        self.requests.append(messages)
        return Reply(self.outputs.pop(0), {})


def tid():
    return uuid.uuid4().hex


@unittest.skipUnless(shutil.which("node") and ma_advisor.WORKER.is_file(),
                     "requires Node and research source checkout")
class MAShadowE2E(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.ds = Recorder()
        self.chat = Chat(self.root.name, [self.ds], independent_environment=True)
        self.owner = "alice"
        self.old = self.chat.create(self.owner)
        self.new = self.chat.create(self.owner)
        ace.save_settings(self.chat.store, self.owner, "manual", "A", False)
        self.old_turn = tid()
        self.second_turn = tid()
        self.send(self.old, self.old_turn, "旧唱机转盘吱呀响", "奶奶拿蜡烛擦皮带")
        self.send(self.old, self.second_turn, "唱片套里发现舞会门票", "这是她的纪念物")
        ace.save_settings(self.chat.store, "bob", "manual", "A", False)
        self.other_turn = tid()
        self.send(self.chat.create("bob"), self.other_turn,
                  "旧唱机转盘吱呀响", "别人的独立记忆", owner="bob")
        self.chat.ma_shadow = True

    def send(self, session, request, cue, answer, owner=None):
        self.ds.outputs.append(answer)
        return self.chat.send(owner or self.owner, session, request, self.ds.name, cue)

    def shadow_events(self, request):
        with self.chat.store.transaction(write=False) as db:
            rows = db.execute("SELECT payload FROM events WHERE topic=? AND actor=?",
                              ("rebuild.ma.shadow", self.owner)).fetchall()
        return [p for row in rows if (p := json.loads(row["payload"]))["turn"] == request]

    def test_real_worker_and_explicit_decision(self):
        req = tid()
        with self.chat.store.transaction(write=False) as db:
            p = ma_advisor.propose(db, self.owner, req, "旧唱机转盘吱呀响",
                {"kind": "direct", "route": "A"}, before=time.time())
            self.assertEqual(p["reason"], "shadow_proposed")
            refs = [r["ref"] for r in p["candidates"]]
            self.assertIn(self.old_turn + ":ai", refs)
            self.assertNotIn(self.other_turn + ":user", refs)
            accepted = ma_advisor.decide(db, self.owner, req, p, self.old_turn + ":ai")
            self.assertEqual(accepted["body"], "奶奶拿蜡烛擦皮带")
            self.assertEqual(ma_advisor.decide(db, self.owner, req, p)["status"], "rejected")

    def test_chat_shadow_and_replay(self):
        req = tid()
        before = len(self.ds.requests)
        result = self.send(self.new, req, "旧唱机转盘吱呀响", "听起来很有趣。")
        self.assertEqual(result, {"state": "done", "answer": "听起来很有趣。"})
        self.assertEqual(len(self.ds.requests), before + 1)
        event, = self.shadow_events(req)
        self.assertEqual(event["reason"], "shadow_proposed")
        self.assertEqual(event["route"], "A")
        self.assertIn(self.old_turn + ":ai", [r["ref"] for r in event["candidates"]])
        self.assertTrue(all("body" not in r and "digest" not in r for r in event["candidates"]))
        self.assertFalse(any("奶奶拿蜡烛擦皮带" in m["content"] for m in self.ds.requests[-1]))
        self.assertEqual(observe.snapshot(self.chat, self.owner, self.new, req)["ace_dispatch"]["route"], "A")
        self.assertEqual(self.chat.send(self.owner, self.new, req, self.ds.name, "旧唱机转盘吱呀响"), result)
        self.assertEqual(len(self.ds.requests), before + 1)
        self.assertEqual(len(self.shadow_events(req)), 1)

    def test_worker_failure_preserves_chat(self):
        req = tid()
        before = len(self.ds.requests)
        with patch("rebuild.ma_advisor.subprocess.run", side_effect=OSError("offline fixture")):
            result = self.send(self.new, req, "旧唱机转盘吱呀响", "正常回答。")
        self.assertEqual(result, {"state": "done", "answer": "正常回答。"})
        self.assertEqual(len(self.ds.requests), before + 1)
        event, = self.shadow_events(req)
        self.assertEqual(event["reason"], "worker_unavailable")
        self.assertEqual(event["candidates"], [])

    def test_default_off(self):
        self.chat.ma_shadow = False
        req = tid()
        with patch("rebuild.ma_advisor.subprocess.run", side_effect=AssertionError("must not run")) as runner:
            self.assertEqual(self.send(self.new, req, "旧唱机转盘吱呀响", "正常回答。")["state"], "done")
            runner.assert_not_called()
        self.assertEqual(self.shadow_events(req), [])


if __name__ == "__main__":
    unittest.main()
