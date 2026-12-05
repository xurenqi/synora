import json
import tempfile
import unittest
import uuid
from unittest.mock import patch

from rebuild.chat import Chat
from rebuild.state_dynamics import evaluate
from rebuild.test_feedback import Capture


def block():
    return {"name":"环境","source":"simulated","properties":{"温度":18,"声音":5,"描述":"室内"},
            "body":"窗边","rules":{"温度":{"mode":"approach","target":24,"seconds":60},
                               "声音":{"mode":"wave","amplitude":2,"seconds":40}}}


class StateDynamicsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a = Capture("a", "answer")
        self.b = Capture("b", "feedback")
        self.chat = Chat(tmp.name,[self.a,self.b])
        self.root = tmp.name

    def test_lazy_values_and_anchor_survives_unrelated_changes(self):
        with patch("rebuild.state_space.time.time",return_value=1000):
            state = self.chat.states.write("owner",[block()],0)
        self.assertEqual(state["blocks"][0]["rules"]["温度"]["since"],1000)
        sample = evaluate(state,1010)["blocks"][0]
        self.assertEqual(sample["properties"]["温度"],19)
        self.assertEqual(sample["properties"]["声音"],7)
        self.assertNotIn("rules",sample)
        self.assertEqual(evaluate(state,1090)["blocks"][0]["properties"]["温度"],24)
        self.assertEqual(evaluate(state,990)["blocks"][0]["properties"]["温度"],18)
        changed = block()
        changed["properties"]["描述"] = "新描述"
        changed["rules"]["温度"]["since"] = -100
        with patch("rebuild.state_space.time.time",return_value=1030):
            saved = self.chat.states.write("owner",[changed],1)
            self.assertEqual(saved["blocks"][0]["rules"]["温度"]["since"],1000)
            self.assertEqual(self.chat.states.write("owner",[changed],2),saved)
            live = self.chat.states.live("owner")
        self.assertEqual(live["blocks"][0]["properties"]["温度"],21)
        self.assertEqual(live["blocks"][0]["properties"]["声音"],3)
        self.assertEqual(len(self.chat.states.history("owner")),2)
        self.assertEqual(len(self.a.requests)+len(self.b.requests),0)
        reopened = Chat(self.root,[self.a,self.b])
        self.assertEqual(evaluate(reopened.states.read("owner"),1030),live)

    def test_original_sample_used_by_later_feedback(self):
        with patch("rebuild.state_space.time.time",return_value=1000):
            self.chat.states.write("owner",[block()],0)
            sid = self.chat.create("owner")
        rid = uuid.uuid4().hex
        with patch("rebuild.chat.time.time",return_value=1020):
            self.chat.send("owner",sid,rid,"a","observe")
        self.assertTrue(any('"温度":20.0' in m["content"] for m in self.a.requests[-1]))
        with patch("rebuild.chat.time.time",return_value=1100):
            self.chat.reflect("owner",sid,rid,"b")
        evidence = json.loads(self.b.requests[-1][-1]["content"])
        sample = evidence["configured_state_at_observation"][0]
        self.assertEqual(sample["properties"]["温度"],20)
        self.assertNotIn("rules",sample)
        self.assertEqual(len(self.a.requests),1)
        self.assertEqual(len(self.b.requests),1)
        self.assertEqual(self.chat.states.read("owner")["revision"],1)

    def test_rule_edit_resets_only_affected_anchor(self):
        with patch("rebuild.state_space.time.time",return_value=1000):
            self.chat.states.write("owner",[block()],0)
        changed=block()
        changed["rules"]["温度"]["target"]=30
        with patch("rebuild.state_space.time.time",return_value=1020):
            state=self.chat.states.write("owner",[changed],1)
        self.assertEqual(state["blocks"][0]["rules"]["温度"]["since"],1020)
        self.assertEqual(state["blocks"][0]["rules"]["声音"]["since"],1000)

    def test_invalid_rules_fail_without_persistence(self):
        variants=[]
        b=block(); b["source"]="user_reported"; variants.append(b)
        b=block(); b["frequency"]={"温度":"stable"}; variants.append(b)
        b=block(); b["rules"]["声音"]["seconds"]=0; variants.append(b)
        b=block(); b["rules"]["声音"]["amplitude"]=-1; variants.append(b)
        b=block(); b["rules"]["温度"]["target"]=float("nan"); variants.append(b)
        b=block(); b["properties"]["温度"]=True; variants.append(b)
        for invalid in variants:
            with self.assertRaises(ValueError):
                self.chat.states.write("owner",[invalid],0)
        self.assertEqual(self.chat.states.read("owner")["revision"],0)
        self.assertEqual(self.chat.states.live("other")["blocks"],[])
