import tempfile
import unittest
import uuid
from rebuild.chat import Chat
from rebuild.test_feedback import Capture
from rebuild import feedback


class Failing(Capture):
    async def complete(self,messages):
        self.requests.append(messages)
        raise OSError("test failure")


class AutoFeedbackTests(unittest.TestCase):
    def test_bootstrap_alternation_cooldown_and_idempotency(self):
        with tempfile.TemporaryDirectory() as root:
            a=Capture("a","answer or A interpretation")
            b=Capture("b",'{"note":"B interpretation","internal_state":{"properties":{"focus":"curious"},"body":""}}')
            chat=Chat(root,[a,b],automatic_feedback=True)
            owner="owner"
            sid=chat.create(owner)
            def send(prompt="hi",rid=None,instance=chat):
                return instance.send(owner,sid,rid or uuid.uuid4().hex,"a",prompt)
            first=uuid.uuid4().hex
            self.assertEqual(send(rid=first)["state"],"done")
            self.assertEqual(len(b.requests),1)
            self.assertEqual(len(a.requests),1)
            self.assertEqual(send(rid=first)["state"],"done")
            self.assertEqual(len(a.requests),1)
            self.assertEqual(len(b.requests),1)
            second=send()
            self.assertEqual(second["state"],"done")
            self.assertTrue(any("B interpretation" in m["content"] for m in a.requests[-2]))
            self.assertEqual(len(a.requests),3)
            self.assertEqual(len(b.requests),1)
            send("short")
            send("short")
            self.assertEqual(len(b.requests),1)
            send("a"*110)
            self.assertEqual(len(b.requests),2)
            reopened=Chat(root,[a,b],automatic_feedback=True)
            for _ in range(11):
                send(instance=reopened)
            self.assertEqual(len(b.requests),2)
            before=len(a.requests)
            send(instance=reopened)
            self.assertEqual(len(a.requests),before+2)
            with chat.store.transaction(write=False) as db:
                self.assertEqual(len(feedback.perspectives(db,owner)),2)
                self.assertEqual(feedback.perspectives(db,"other"),[])
                self.assertEqual(db.execute("SELECT COUNT(*) FROM model_calls WHERE slot=?",(feedback.SLOT,)).fetchone()[0],4)

    def test_failure_preserves_reply_and_counts_as_attempt(self):
        with tempfile.TemporaryDirectory() as root:
            a=Capture("a","valid chat")
            b=Failing("b","")
            chat=Chat(root,[a,b],automatic_feedback=True)
            sid=chat.create("owner")
            def send():
                return chat.send("owner",sid,uuid.uuid4().hex,"a","hi")
            self.assertEqual(send(),{"state":"done","answer":"valid chat"})
            self.assertEqual(len(b.requests),1)
            send()
            send()
            send()
            self.assertEqual(len(b.requests),1)
            with chat.store.transaction(write=False) as db:
                self.assertEqual(db.execute("SELECT status FROM model_calls WHERE provider='b' AND slot=?",(feedback.SLOT,)).fetchone()[0],"uncertain")
            self.assertEqual(len(chat.history("owner",sid)),4)
