import tempfile
import unittest
import uuid
import json

from rebuild.chat import Chat
from rebuild.cognition import memory_search
from synora.runtime import Reply

class MockProvider:
    name="DeepSeek"
    model="test"
    async def complete(self,messages):
        return Reply("收到。",{"prompt_tokens":5,"completion_tokens":2,"total_tokens":7})

class SessionMenuTests(unittest.TestCase):
    def test_pin_rename_delete_restore_and_owner_isolation(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[MockProvider()])
            a=chat.create("alice","会话A")
            b=chat.create("alice","会话B")
            foreign=chat.create("bob","私有")
            self.assertEqual(chat.sessions("alice")[0]["id"],b)
            chat.update_session("alice",a,"pin",True)
            self.assertEqual(chat.sessions("alice")[0]["id"],a)
            chat.update_session("alice",a,"rename","  新名字  ")
            self.assertEqual(chat.sessions("alice")[0]["title"],"新名字")
            with self.assertRaises(KeyError):
                chat.update_session("alice",foreign,"pin",True)
            with self.assertRaises(ValueError):
                chat.update_session("alice",a,"archive",True)
            chat.send("alice",a,uuid.uuid4().hex,"DeepSeek","记忆测试物")
            self.assertEqual(len(memory_search(chat.store,"alice","记忆测试物")["history"]),1)
            with self.assertRaises(ValueError):
                chat.update_session("alice",a,"delete",False)
            chat.update_session("alice",a,"delete",True)
            self.assertEqual([r["id"] for r in chat.sessions("alice")],[b])
            self.assertEqual(chat.sessions("alice",deleted=True)[0]["id"],a)
            self.assertEqual(memory_search(chat.store,"alice","记忆测试物")["history"],[])
            with self.assertRaises(KeyError):
                chat.history("alice",a)
            with self.assertRaises(KeyError):
                chat.export_session("alice",a)
            with self.assertRaises(KeyError):
                chat.update_session("bob",a,"restore",True)
            chat.update_session("alice",a,"restore",True)
            self.assertEqual(chat.history("alice",a)[0]["prompt"],"记忆测试物")
            self.assertEqual(chat.sessions("alice",deleted=True),[])
            self.assertEqual(len(memory_search(chat.store,"alice","记忆测试物")["history"]),1)

    def test_latest_turn_timestamp_is_owner_scoped_and_independent_of_pins(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[MockProvider()])
            old=chat.create("alice","old")
            new=chat.create("alice","new")
            empty=chat.create("alice","empty")
            other=chat.create("bob","other")
            chat.send("alice",new,uuid.uuid4().hex,"DeepSeek","first")
            chat.send("alice",old,uuid.uuid4().hex,"DeepSeek","latest")
            chat.update_session("alice",new,"pin",True)
            chat.send("bob",other,uuid.uuid4().hex,"DeepSeek","separate")
            rows=chat.sessions("alice")
            self.assertEqual(rows[0]["id"],new)
            by_id={r["id"]:r["latest_turn_at"] for r in rows}
            self.assertEqual(set(by_id),{old,new,empty})
            self.assertIsNone(by_id[empty])
            self.assertEqual(by_id[old],chat.history("alice",old)[-1]["created"])
            self.assertGreater(by_id[old],by_id[new])
            chat.update_session("alice",old,"delete",True)
            self.assertNotIn(old,{r["id"] for r in chat.sessions("alice")})

    def test_export_full_history_default_no_internal_data(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[MockProvider()])
            a=chat.create("alice","导出")
            first=uuid.uuid4().hex
            chat.send("alice",a,first,"DeepSeek","真实消息")
            chat.send("alice",a,uuid.uuid4().hex,"DeepSeek","引用消息",{"turn":first,"role":"ai"})
            with chat.store.transaction() as db:
                for i in range(105):
                    turn=uuid.uuid4().hex
                    event=chat.store._event(db,"rebuild.chat.requested",{"session":a,"turn":turn,"private":"private-context"}, "alice")
                    db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,'done',?)",(turn,a,event,"DeepSeek",f"old{i}","done",i+1))
            self.assertEqual(len(chat.history("alice",a)),100)
            result=chat.export_session("alice",a)
            self.assertEqual(len(result["turns"]),107)
            self.assertFalse(result["includes_details"])
            self.assertNotIn("private-context",json.dumps(result))
            self.assertNotIn(first,json.dumps(result))
            self.assertNotIn("details",result["turns"][-1])
            self.assertEqual(result["turns"][-1]["quote"]["body"],"收到。")
            detail=chat.export_session("alice",a,True)
            self.assertEqual(detail["turns"][-1]["details"]["usage"]["total_tokens"],7)
            self.assertNotIn("private-context",json.dumps(detail))
            with self.assertRaises(KeyError):
                chat.export_session("bob",a,True)
            with self.assertRaises(ValueError):
                chat.export_session("alice",a,"true")

if __name__=="__main__":
    unittest.main()
