import json
import tempfile
import unittest
import uuid
from unittest.mock import patch

from rebuild.chat import Chat
from rebuild.test_feedback import Capture
from rebuild import feedback


class CognitiveRoutingTests(unittest.TestCase):
    def test_qwen_selects_only_useful_context(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Capture("DeepSeek","natural reply")
            q=Capture("Qwen",json.dumps({"note":"private environmental analysis","internal_state":{"properties":{"focus":"private focus"},"body":""},"chat_context":"I like books."}))
            chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=True)
            owner="owner"
            sid=chat.create(owner)
            chat.layers.write(owner,"L2","private unfiltered memory",0)
            recalled={"provider":"Qwen","turn":"historical","body":"private associative memory","observed_at":1}
            with patch("rebuild.recall.choose",return_value=recalled):
                first=uuid.uuid4().hex
                chat.send(owner,sid,first,"DeepSeek","I like books.")
            self.assertEqual(len(ds.requests),1)
            self.assertEqual(len(q.requests),1)
            data=json.loads(q.requests[0][-1]["content"])
            self.assertEqual(data["owner_notes"],"private unfiltered memory")
            self.assertIn("温度(℃)",data["configured_state_at_observation"][0]["properties"])
            self.assertEqual(data["associative_recall_at_observation"],{k:v for k,v in recalled.items() if k!="provider"})
            self.assertNotIn("reply_provider",data["observation"])
            self.assertIn("chat_context",q.requests[0][0]["content"])
            self.assertFalse(any("private" in m["content"] or "独立模拟环境" in m["content"] for m in ds.requests[0]))
            chat.send(owner,sid,uuid.uuid4().hex,"DeepSeek","next")
            self.assertEqual(sum(m["content"].count("I like books.") for m in ds.requests[-1]),1)
            # Cross-session context still carries the selected original quote.
            sid=chat.create(owner)
            chat.send(owner,sid,uuid.uuid4().hex,"DeepSeek","next")
            self.assertEqual(len(q.requests),1)
            all_text="\n".join(m["content"] for m in ds.requests[-1])
            self.assertIn("I like books.",all_text)
            self.assertNotIn("private",all_text)
            self.assertNotIn("独立模拟环境",all_text)
            with self.assertRaises(PermissionError):
                chat.reflect(owner,sid,first,"DeepSeek")
            q.answer=json.dumps({"note":"nothing important","chat_context":""})
            for _ in range(4):
                chat.send(owner,sid,uuid.uuid4().hex,"DeepSeek","hello")
            self.assertEqual(len(q.requests),2)
            chat.send(owner,sid,uuid.uuid4().hex,"DeepSeek","next")
            self.assertFalse(any("I like books." in m["content"] for m in ds.requests[-1]))
            with chat.store.transaction(write=False) as db:
                self.assertIsNone(feedback.selected_context(db,owner,0))
                self.assertIsNone(feedback.selected_context(db,"other",0))

    def test_no_qwen_no_raw_fallback(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Capture("DeepSeek","reply")
            chat=Chat(root,[ds],independent_environment=True,automatic_feedback=True)
            sid=chat.create("owner")
            chat.layers.write("owner","L2","unfiltered notes",0)
            chat.send("owner",sid,uuid.uuid4().hex,"DeepSeek","hello")
            self.assertEqual(len(ds.requests),1)
            self.assertFalse(any("unfiltered notes" in m["content"] or "独立模拟环境" in m["content"] for m in ds.requests[0]))

    def test_environment_updates_only_on_significant_change(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Capture("DeepSeek","reply")
            q=Capture("Qwen",json.dumps({"note":"understood","chat_context":""}))
            chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=True)
            sid=chat.create("owner")
            values={"天气":"晴天","时段":"白天","温度(℃)":23,"光照(0–100)":70,"声音":"安静"}
            def sample(owner,now):
                return {"engine":"test","blocks":[{"name":"独立模拟环境","properties":dict(values),"body":"","source":"simulated"}]}
            def send(n):
                for _ in range(n):
                    chat.send("owner",sid,uuid.uuid4().hex,"DeepSeek","hi")
            def observed():
                return json.loads(q.requests[-1][-1]["content"])
            with patch("rebuild.environment.sample",side_effect=sample):
                send(1)
                self.assertEqual(len(q.requests),1)
                self.assertIn("configured_state_at_observation",observed())
                values.update({"天气":"多云","温度(℃)":24,"光照(0–100)":65,"声音":"远处鸟鸣"})
                send(3)
                self.assertEqual(len(q.requests),1)
                send(3)
                self.assertEqual(len(q.requests),2)
                self.assertNotIn("configured_state_at_observation",observed())
                self.assertEqual(observed()["environment_update"],"无明显变化")
                values["温度(℃)"]=26
                send(3)
                self.assertEqual(len(q.requests),3)
                self.assertEqual(observed()["configured_state_at_observation"][0]["properties"]["温度(℃)"],26)
                values["天气"]="下雨"
                send(3)
                self.assertEqual(len(q.requests),4)
                self.assertIn("configured_state_at_observation",observed())
            self.assertFalse(any("独立模拟环境" in m["content"] for req in ds.requests for m in req))
