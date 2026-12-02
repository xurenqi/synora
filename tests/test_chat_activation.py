import tempfile
import unittest
from pathlib import Path
from synora.store import Store, Conflict
from synora.chat import Chat
from synora.chat_activation import Activation, CONSUMER
from synora.chat_worker import configure, serve
from synora.events import EventConsumer

class ActivationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"test.db"
        self.store=Store(self.path)
        self.chat=Chat(self.store)
        self.human=self.chat.member("Human")
        self.ai=self.chat.member("AI","ai")
        self.room=self.chat.room("Room",[self.human,self.ai])
        self.config={"providers":{"mock":{"kind":"mock"}},"bindings":{self.ai:"mock"}}
        self.consumer=EventConsumer(self.store,CONSUMER)
        self.activation=Activation(self.store)

    async def test_boundary_excludes_old_targets_and_survives_restart(self):
        self.chat.send(self.room,self.human,"old target","old",target=self.ai)
        with self.assertRaises(Conflict):
            self.activation.require(self.consumer,self.config)
        boundary=self.activation.initialize(self.consumer,self.config)
        self.assertEqual(boundary,{"baseline":1,"created":True})
        self.assertEqual(self.store.usage(),[])
        self.chat.send(self.room,self.human,"ordinary","ordinary")
        asked=self.chat.send(self.room,self.human,"new target","new",target=self.ai)
        reopened=Store(self.path)
        consumer=EventConsumer(reopened,CONSUMER)
        activation=Activation(reopened)
        self.assertEqual(activation.initialize(consumer,self.config),{"baseline":1,"created":False})
        self.assertEqual(activation.require(consumer,self.config)["cursor"],1)
        receipt=await serve(consumer,configure(Chat(reopened),self.config))
        self.assertEqual(receipt["processed"],3)
        self.assertEqual(len(reopened.usage()),1)
        self.assertEqual(self.chat.history(self.room,self.human)[-1]["reply_to"],asked["seq"])
        self.assertEqual((await serve(consumer,configure(Chat(reopened),self.config)))["processed"],0)

    async def test_binding_change_and_alternative_consumer_rejected(self):
        self.activation.initialize(self.consumer,self.config)
        changed={"providers":{"another":{"kind":"mock"}},"bindings":{self.ai:"another"}}
        for method in (self.activation.initialize,self.activation.require):
            with self.assertRaises(Conflict):
                method(self.consumer,changed)
            with self.assertRaises(ValueError):
                method(EventConsumer(self.store,"alternate"),self.config)

    async def test_existing_delivery_not_skipped(self):
        self.chat.send(self.room,self.human,"old","old")
        self.assertIsNotNone(self.consumer.claim())
        with self.assertRaises(Conflict):
            self.activation.initialize(self.consumer,self.config)
        self.assertEqual(self.consumer.status()["cursor"],0)
        self.assertEqual(self.consumer.status()["delivery"]["status"],"leased")
