import json
import tempfile
import unittest
import uuid
from unittest.mock import patch

from rebuild.chat import Chat
from rebuild import recall, feedback
from rebuild.test_feedback import Capture


def environment(sound):
    return [{"name":"环境","source":"simulated","properties":{"声音":sound},"body":""}]


class RecallTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a=Capture("a","ordinary answer")
        self.b=Capture("b","old summary: discussed a book")
        self.chat=Chat(tmp.name,[self.a,self.b])
        self.root=tmp.name
        self.owner="owner"
        with patch("rebuild.chat.time.time",return_value=1000):
            self.sid=self.chat.create(self.owner)
            self.chat.states.write(self.owner,environment("窗外雨声"),0)
            self.old=uuid.uuid4().hex
            self.chat.send(self.owner,self.sid,self.old,"a","old conversation")
            self.chat.reflect(self.owner,self.sid,self.old,"b")
        with patch("rebuild.chat.time.time",return_value=5000):
            self.chat.states.write(self.owner,environment("风铃"),1)
            latest=uuid.uuid4().hex
            self.chat.send(self.owner,self.sid,latest,"a","recent conversation")
            self.b.answer="new unrelated judgment"
            self.chat.reflect(self.owner,self.sid,latest,"b")
            self.chat.states.write(self.owner,environment("雨声渐弱"),2)

    def choose(self, owner, now, state=None):
        with self.chat.store.transaction(write=False) as db:
            state=state or self.chat.states._read(db,owner)
            notes=feedback.perspectives(db,owner)
            return recall.choose(db,owner,state,notes,now,"fixed-request")

    def test_association_requires_age_overlap_and_chance(self):
        with patch("rebuild.recall.CHANCE",1):
            item=self.choose(self.owner,6000)
            self.assertEqual(item["turn"],self.old)
            self.assertEqual(item["body"],"old summary: discussed a book")
            self.assertEqual(item,self.choose(self.owner,6000))
            self.assertIsNone(self.choose(self.owner,2000))
            self.assertIsNone(self.choose("other",6000,{"blocks":environment("雨声")}))
            self.assertIsNone(self.choose(self.owner,6000,{"blocks":environment("海浪")}))
        with patch("rebuild.recall.CHANCE",0):
            self.assertIsNone(self.choose(self.owner,6000))

    def test_one_transient_summary_sent_and_preserved_in_original_observation(self):
        rid=uuid.uuid4().hex
        calls=len(self.a.requests)+len(self.b.requests)
        with patch("rebuild.chat.time.time",return_value=6000),patch("rebuild.recall.CHANCE",1):
            self.chat.send(self.owner,self.sid,rid,"a","new question")
        self.assertEqual(len(self.a.requests)+len(self.b.requests),calls+1)
        messages=self.a.requests[-1]
        self.assertTrue(messages[-2]["content"].startswith("Transient associative recall"))
        self.assertIn("old summary: discussed a book",messages[-2]["content"])
        self.assertNotIn("old conversation",messages[-2]["content"])
        self.assertEqual(messages[-1]["content"],"new question")
        with patch("rebuild.chat.time.time",return_value=7000),patch("rebuild.recall.CHANCE",0):
            self.chat.states.write(self.owner,environment("海浪"),3)
            self.chat.reflect(self.owner,self.sid,rid,"b")
            data=json.loads(self.b.requests[-1][-1]["content"])
            self.assertEqual(data["associative_recall_at_observation"]["turn"],self.old)
            self.chat.send(self.owner,self.sid,uuid.uuid4().hex,"a","next question")
        self.assertFalse(any(m["content"].startswith("Transient associative recall") for m in self.a.requests[-1]))

    def test_optional_recall_never_displaces_history(self):
        with self.chat.store.transaction(write=False) as db:
            state=self.chat.states._read(db,self.owner)
            args=(db,self.owner,[("history","answer")],"question",state)
            plan=self.chat.layers.assemble(*args)
            item={"provider":"b","turn":self.old,"body":"remembered","observed_at":1000}
            with patch("rebuild.layers.BUDGET",plan.units):
                limited=self.chat.layers.assemble(*args,remembered=item)
            self.assertEqual(limited.messages,plan.messages)
