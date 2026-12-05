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
            q=Capture("Qwen",json.dumps({"note":"private environmental analysis","internal_state":{"properties":{"focus":"private focus"},"body":""},"chat_context":"I remember that we discussed books."}))
            chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=True)
            owner="owner"
            sid=chat.create(owner)
            chat.layers.write(owner,"L2","private unfiltered memory",0)
            recalled={"provider":"Qwen","turn":"historical","body":"private associative memory","observed_at":1}
            with patch("rebuild.recall.choose",return_value=recalled):
                first=uuid.uuid4().hex
                chat.send(owner,sid,first,"DeepSeek","hello")
            self.assertEqual(len(ds.requests),1)
            self.assertEqual(len(q.requests),1)
            data=json.loads(q.requests[0][-1]["content"])
            self.assertEqual(data["owner_notes"],"private unfiltered memory")
            self.assertIn("温度(℃)",data["configured_state_at_observation"][0]["properties"])
            self.assertEqual(data["associative_recall_at_observation"],recalled)
            self.assertIn("chat_context",q.requests[0][0]["content"])
            self.assertFalse(any("private" in m["content"] or "独立模拟环境" in m["content"] for m in ds.requests[0]))
            chat.send(owner,sid,uuid.uuid4().hex,"DeepSeek","next")
            self.assertEqual(len(q.requests),1)
            all_text="\n".join(m["content"] for m in ds.requests[-1])
            self.assertIn("I remember that we discussed books.",all_text)
            self.assertNotIn("private",all_text)
            self.assertNotIn("独立模拟环境",all_text)
            with self.assertRaises(PermissionError):
                chat.reflect(owner,sid,first,"DeepSeek")
            q.answer=json.dumps({"note":"nothing important","chat_context":""})
            for _ in range(5):
                chat.send(owner,sid,uuid.uuid4().hex,"DeepSeek","hello")
            self.assertEqual(len(q.requests),2)
            chat.send(owner,sid,uuid.uuid4().hex,"DeepSeek","next")
            self.assertFalse(any("I remember that we discussed books." in m["content"] for m in ds.requests[-1]))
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
