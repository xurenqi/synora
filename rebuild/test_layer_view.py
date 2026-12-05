import tempfile
import unittest
import uuid

from rebuild.chat import Chat
from rebuild.layer_view import view
from synora.runtime import Reply

class Capture:
    name="DeepSeek"
    model="test"
    def __init__(self): self.requests=[]
    async def complete(self,messages):
        self.requests.append(messages)
        return Reply("真实回复",{})

class LayerViewTests(unittest.TestCase):
    def test_recorded_context_and_current_history_distinguished(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Capture()
            chat=Chat(root,[ds],independent_environment=True)
            a=chat.create("a")
            b=chat.create("b")
            self.assertEqual(view(chat,"a",a)["archive_count"],0)
            chat.layers.write("a","L1","真实长期内容",0)
            first=uuid.uuid4().hex
            chat.send("a",a,first,"DeepSeek","第一条")
            second=uuid.uuid4().hex
            chat.send("a",a,second,"DeepSeek","第二条")
            chat.layers.write("a","L1","新的长期内容",1)
            chat.send("b",b,uuid.uuid4().hex,"DeepSeek","别人的对话")
            v=view(chat,"a",a)
            self.assertEqual(v["latest"]["history"][0]["id"],first)
            self.assertEqual(v["latest"]["retained"],1)
            self.assertEqual(v["latest"]["layers"]["L1"]["body"],"真实长期内容")
            self.assertEqual([r["id"] for r in v["candidate"]],[first,second])
            self.assertEqual(v["archive_count"],2)
            self.assertEqual(len(ds.requests),3)
            with self.assertRaises(KeyError): view(chat,"a",b)
            chat.update_session("a",a,"delete",True)
            self.assertEqual(view(chat,"a")["archive_count"],0)
            with self.assertRaises(KeyError): view(chat,"a",a)
    def test_old_record_has_no_invented_snapshot(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[Capture()])
            s=chat.create("a")
            with chat.store.transaction() as db:
                tid=uuid.uuid4().hex
                e=chat.store._event(db,"rebuild.chat.requested",{"session":s,"turn":tid},"a")
                db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,'done',?)",(tid,s,e,"DeepSeek","旧消息","旧回复",1))
            v=view(chat,"a",s)
            self.assertFalse(v["latest"]["recorded"])
            self.assertNotIn("history",v["latest"])
            self.assertEqual(v["candidate"][0]["prompt"],"旧消息")
