import tempfile
import unittest
import time
from pathlib import Path
from synora.store import Store, Conflict
from synora.chat import Chat

class GroupManagementTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"test.db"
        self.chat=Chat(Store(self.path))
        self.a=self.chat.member("Owner")
        self.b=self.chat.member("Invitee")
        self.c=self.chat.member("Other")
        self.ai=self.chat.member("AI","ai")
        self.room=self.chat.create_room(self.a,"Group","a"*32)["id"]

    def test_creation_and_ownership(self):
        self.assertEqual(self.chat.create_room(self.a,"Group","a"*32)["id"],self.room)
        with self.assertRaises(PermissionError):
            self.chat.create_room(self.b,"Different","a"*32)
        with self.assertRaises(PermissionError):
            self.chat.create_room(self.ai,"AI group","b"*32)
        self.assertEqual(self.chat.rooms(self.a)[0]["is_owner"],1)
        with self.assertRaises(PermissionError):
            self.chat.rename_room(self.room,self.b,"Hijack")
        self.chat.rename_room(self.room,self.a,"Renamed")
        self.assertEqual(self.chat.rooms(self.a)[0]["name"],"Renamed")
        with self.assertRaises(Conflict):
            self.chat.leave_room(self.room,self.a)

    def test_invitation_requires_recipient_consent(self):
        self.chat.send(self.room,self.a,"Prior message","one")
        invite=self.chat.invite(self.room,self.a,self.b)["id"]
        self.assertEqual(self.chat.invite(self.room,self.a,self.b)["id"],invite)
        self.assertEqual(self.chat.invitations(self.a)[0]["direction"],"outgoing")
        self.assertEqual(self.chat.invitations(self.b)[0]["direction"],"incoming")
        self.assertEqual(self.chat.invitations(self.c),[])
        with self.assertRaises(PermissionError):
            self.chat.history(self.room,self.b)
        with self.assertRaises(PermissionError):
            self.chat.decide_invite(self.c,invite,"accepted")
        with self.assertRaises(PermissionError):
            self.chat.decide_invite(self.a,invite,"accepted")
        self.chat.decide_invite(self.b,invite,"accepted")
        self.chat.decide_invite(self.b,invite,"accepted")
        reopened=Chat(Store(self.path))
        self.assertEqual(reopened.history(self.room,self.b)[0]["body"],"Prior message")
        self.assertEqual(reopened.invitations(self.b),[])
        with self.assertRaises(PermissionError):
            reopened.invite(self.room,self.b,self.c)
        with self.assertRaises(PermissionError):
            reopened.kick_member(self.room,self.b,self.a)
        reopened.kick_member(self.room,self.a,self.b)
        with self.assertRaises(PermissionError):
            reopened.history(self.room,self.b)

    def test_revoke_decline_expiry_and_leave(self):
        one=self.chat.invite(self.room,self.a,self.b)["id"]
        self.chat.decide_invite(self.a,one,"revoked")
        with self.assertRaises(Conflict):
            self.chat.decide_invite(self.b,one,"accepted")
        two=self.chat.invite(self.room,self.a,self.b)["id"]
        self.chat.decide_invite(self.b,two,"declined")
        three=self.chat.invite(self.room,self.a,self.b)["id"]
        with self.chat.store.transaction() as db:
            db.execute("UPDATE chat_invites SET expires=? WHERE id=?",(time.time()-1,three))
        self.assertEqual(self.chat.invitations(self.b),[])
        with self.assertRaises(Conflict):
            self.chat.decide_invite(self.b,three,"accepted")
        four=self.chat.invite(self.room,self.a,self.b)["id"]
        self.chat.decide_invite(self.b,four,"accepted")
        self.chat.leave_room(self.room,self.b)
        self.assertEqual(self.chat.rooms(self.b),[])
        with self.assertRaises(PermissionError):
            self.chat.invite(self.room,self.a,self.ai)

    def test_legacy_owner_assignment_is_explicit(self):
        legacy=self.chat.room("Legacy",[self.a,self.b])
        with self.assertRaises(PermissionError):
            self.chat.rename_room(legacy,self.a,"No")
        self.chat.claim_room(legacy,self.a)
        self.chat.claim_room(legacy,self.a)
        with self.assertRaises(Conflict):
            self.chat.claim_room(legacy,self.b)
        self.assertEqual(next(r for r in self.chat.rooms(self.a) if r["id"]==legacy)["is_owner"],1)
