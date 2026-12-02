import tempfile
import unittest
from pathlib import Path
from synora.store import Store
from synora.chat import Chat

class ConversationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"test.db"
        self.chat=Chat(Store(self.path))
        self.a=self.chat.member("A")
        self.b=self.chat.member("B")
        self.c=self.chat.member("C")
        self.r=self.chat.room("Shared",[self.a,self.b])
        self.private=self.chat.room("Private",[self.b,self.c])

    def test_summary_read_cursor_and_isolation(self):
        one=self.chat.send(self.r,self.b,"hello","1")
        self.chat.send(self.private,self.c,"private secret","2")
        two=self.chat.send(self.r,self.b,"world","3")
        self.chat.send(self.r,self.a,"my own","4")
        rooms=self.chat.rooms(self.a)
        self.assertEqual(len(rooms),1)
        self.assertEqual(rooms[0]["last_body"],"my own")
        self.assertEqual(rooms[0]["unread"],2)
        self.assertEqual(rooms[0]["last_sender"],"A")
        self.chat.mark_read(self.r,self.a,two["seq"])
        self.chat.mark_read(self.r,self.a,one["seq"])
        self.assertEqual(Chat(Store(self.path)).rooms(self.a)[0]["unread"],0)
        self.assertEqual(next(r for r in self.chat.rooms(self.b) if r["id"]==self.r)["unread"],1)
        with self.assertRaises(PermissionError):
            self.chat.mark_read(self.private,self.a,one["seq"])
        with self.assertRaises(ValueError):
            self.chat.mark_read(self.r,self.a,one["seq"]+1)
        self.chat.remove_member(self.r,self.a)
        self.assertEqual(self.chat.rooms(self.a),[])
        self.chat.add_member(self.r,self.a)
        self.assertEqual(self.chat.rooms(self.a)[0]["unread"],2)

    def test_display_name_does_not_change_identity(self):
        identity=self.chat.rename(self.a,"New name")
        self.assertEqual(identity["id"],self.a)
        self.assertEqual(identity["name"],"New name")
        self.assertEqual(self.chat.rooms(self.a)[0]["id"],self.r)
        ai=self.chat.member("AI","ai")
        with self.assertRaises(PermissionError):
            self.chat.rename(ai,"Another")
        with self.assertRaises(ValueError):
            self.chat.rename(self.a," ")
