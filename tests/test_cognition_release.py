"""Release-boundary tests, no real gateway or authentication provider."""
import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from synora.chat import Chat
from synora.chat_choices import ChatChoices
from synora.chat_live import LiveChat, AIUnavailable
from synora.chat_activation import Activation, CONSUMER
from synora.events import EventConsumer
from synora.store import Store

class ReleaseTests(unittest.TestCase):
    def test_policy_mismatch_and_rollback_leave_ordinary_chat_ready(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            store=Store(root/"chat.db");chat=Chat(store)
            human=chat.member("Human");ai=chat.member("AI","ai")
            room=chat.room("private",[human,ai])
            sock=socket.socket(socket.AF_UNIX)
            self.addCleanup(sock.close)
            path=root/"provider.sock";sock.bind(str(path))
            cfg={"providers":{"a":{"kind":"shared","model":"fixture","socket":str(path),"max_tokens":128}},"bindings":{ai:"a"}}
            Activation(store).initialize(EventConsumer(store,CONSUMER),cfg)
            web=LiveChat(store,cfg,root/"grant")
            worker=LiveChat(store,cfg,root/"grant")
            policy={"room":room,"human":human,"after_chat_event":0,"principals":["a"]}
            def guard(db,target,digest):
                if not web.cognition_ready(db,target,digest):raise AIUnavailable("policy mismatch")
            choices=ChatChoices(chat,policy,ai,admit=guard)
            msg=chat.send(room,human,"fixture","first",target=ai)
            with patch("synora.chat_live.grant_active",return_value=True):
                worker.pulse([ai])
                self.assertTrue(web.member_ready(ai))
                with self.assertRaises(AIUnavailable):choices.select(room,human,msg["seq"])
                worker.source_policy="wrong"
                worker.pulse([ai])
                with self.assertRaises(AIUnavailable):choices.select(room,human,msg["seq"])
                worker.source_policy=choices.policy_hash
                worker.pulse([ai])
                self.assertEqual(choices.select(room,human,msg["seq"]),{"status":"selected"})
                worker.close()
                self.assertFalse(web.member_ready(ai))
                rollback=LiveChat(store,cfg,root/"grant");rollback.pulse([ai])
                self.assertTrue(web.member_ready(ai))
                with store.transaction(write=False) as db:
                    self.assertFalse(web.cognition_ready(db,ai,choices.policy_hash))
                # Revocation remains possible when only ordinary chat is running.
                self.assertEqual(choices.select(room,human,msg["seq"],revoke=True),{"status":"revoked"})
                with self.assertRaises(AIUnavailable):
                    chat.send(room,human,"opt in","new",target=ai,context_choice=
                        lambda db,seq,replay:choices.record_context(db,room,human,ai,seq,replay))
                self.assertEqual(len(chat.history(room,human)),1)
                self.assertEqual(store.usage(),[])
