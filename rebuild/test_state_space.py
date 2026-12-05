import io
import json
import tempfile
import unittest
import uuid
from rebuild.chat import Chat, make_app
from rebuild.test_feedback import Capture
from synora.store import Conflict


def block(value, name="环境"):
    return {"name": name, "source": "simulated",
            "properties": {"温度": value, "描述": "雨声", "标签": ["室内", "夜晚"]},
            "body": "窗边"}


class StateSpaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a = Capture("a", "answer")
        self.b = Capture("b", "judgment")
        self.chat = Chat(tmp.name, [self.a, self.b])
        self.root = tmp.name

    def test_dynamic_properties_revision_and_isolation(self):
        state = self.chat.states
        self.assertEqual(state.read("owner")["blocks"], [])
        one = state.write("owner", [block(18)], 0)
        self.assertEqual(one["revision"], 1)
        two = state.write("owner", [block(20), block(True, "内部状态")], 1)
        self.assertEqual(two["revision"], 2)
        self.assertEqual(state.write("owner", two["blocks"], 2), two)
        with self.assertRaises(Conflict):
            state.write("owner", [], 1)
        self.assertEqual(state.read("other")["blocks"], [])
        self.assertEqual(state.history("other"), [])
        reopened = Chat(self.root, [self.a, self.b])
        self.assertEqual(reopened.states.read("owner"), two)
        self.assertEqual([x["revision"] for x in reopened.states.history("owner")], [2, 1])
        self.assertEqual(reopened.states.write("owner", one["blocks"], 2)["revision"], 3)

    def test_feedback_reads_original_state_not_changed_environment(self):
        sid = self.chat.create("owner")
        rid = uuid.uuid4().hex
        self.chat.states.write("owner", [block(18)], 0)
        self.assertEqual(len(self.a.requests), 0)
        self.chat.send("owner", sid, rid, "a", "observe")
        self.assertTrue(any('"温度":18' in m["content"] for m in self.a.requests[-1]))
        self.chat.states.write("owner", [block(30)], 1)
        self.chat.reflect("owner", sid, rid, "b")
        data = json.loads(self.b.requests[-1][-1]["content"])
        self.assertEqual(data["configured_state_at_observation"][0]["properties"]["温度"], 18)
        self.chat.send("owner", sid, uuid.uuid4().hex, "b", "next")
        self.assertTrue(any('"温度":30' in m["content"] for m in self.b.requests[-1]))
        other = self.chat.create("other")
        self.chat.send("other", other, uuid.uuid4().hex, "a", "private")
        self.assertFalse(any("Configured state data" in m["content"] for m in self.a.requests[-1]))

    def test_invalid_and_large_state_rejected_without_update(self):
        for invalid in ([block(float("nan"))], [block({"x":1})],
                        [block(18),block(20)], [block("x"*500),block("x"*500,"b")]):
            with self.assertRaises(ValueError):
                self.chat.states.write("owner", invalid, 0)
        self.assertEqual(self.chat.states.read("owner")["revision"], 0)
        self.assertEqual(len(self.a.requests), 0)

    def test_api_auth_and_history(self):
        app = make_app(self.chat, lambda env: env.get("owner"), "https://example.test")
        def call(path, data=None, owner="owner"):
            raw = json.dumps(data).encode() if data is not None else b""
            statuses = []
            body = app({"PATH_INFO":path,"REQUEST_METHOD":"POST" if data is not None else "GET",
                        "owner":owner,"HTTP_ORIGIN":"https://example.test","CONTENT_TYPE":"application/json",
                        "CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw)},
                        lambda status, headers: statuses.append(status))
            return statuses[0],json.loads(b"".join(body))
        self.assertTrue(call("/api/state",owner=None)[0].startswith("401"))
        self.assertTrue(call("/api/state",{"blocks":[block(18)],"revision":0})[0].startswith("200"))
        self.assertEqual(call("/api/state/history")[1][0]["blocks"], [block(18)])
        self.assertEqual(call("/api/state",owner="other")[1]["blocks"], [])
        self.assertTrue(call("/api/state",{"blocks":[],"revision":0})[0].startswith("409"))

    def test_frequency_projection_preserves_prefix_when_fast_state_changes(self):
        stable = {"name": "环境", "source": "simulated",
                  "properties": {"房间": "室内", "温度": 18, "光照": "暗"},
                  "frequency": {"房间": "stable", "光照": "slow"},
                  "body": "安静", "body_frequency": "fast"}
        owner = "owner"
        for layer, text in [("L0", "rules"), ("L1", "identity"), ("L2", "notes")]:
            self.chat.layers.write(owner, layer, text, 0)
        self.chat.states.write(owner, [stable], 0)
        with self.chat.store.transaction(write=False) as db:
            a = self.chat.layers.assemble(db, owner, [("old", "reply")], "question",
                                          self.chat.states._read(db, owner))
        changed = {**stable, "properties": {"光照": "暗", "温度": 30, "房间": "室内"},
                   "body": "雨声"}
        self.chat.states.write(owner, [changed], 1)
        with self.chat.store.transaction(write=False) as db:
            b = self.chat.layers.assemble(db, owner, [("old", "reply")], "question",
                                          self.chat.states._read(db, owner))
        self.assertEqual(a.messages[:-2], b.messages[:-2])
        self.assertEqual([m["content"] for m in b.messages[-4:-2]], ["old", "reply"])
        self.assertIn('"温度":30', b.messages[-2]["content"])
        self.assertIn("雨声", b.messages[-2]["content"])
        self.assertIn('"房间":"室内"', b.messages[3]["content"])
        self.assertIn('"光照":"暗"', b.messages[4]["content"])
        self.assertNotIn("温度", b.messages[3]["content"])
        self.assertEqual(b.messages[-1]["content"], "question")
        with self.assertRaises(ValueError):
            self.chat.states.write(owner, [{**stable, "frequency": {"温度": "invalid"}}], 2)
        with self.assertRaises(ValueError):
            self.chat.states.write(owner, [{**stable, "frequency": {"不存在": "stable"}}], 2)
