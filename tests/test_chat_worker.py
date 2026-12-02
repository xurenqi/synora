import asyncio
import tempfile
import unittest
from pathlib import Path
from synora import Store
from synora.chat import Chat
from synora.events import EventConsumer
from synora.chat_worker import configure, serve

class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=Store(Path(tmp.name)/"test.db")
        self.chat=Chat(self.store)
        self.human=self.chat.member("test-human")
        self.ai=self.chat.member("mock-ai","ai")
        self.room=self.chat.room("test-room",[self.human,self.ai])
        self.config={"providers":{"mock":{"kind":"mock"}},"bindings":{self.ai:"mock"}}

    async def test_worker_end_to_end_and_reopen(self):
        self.chat.send(self.room,self.human,"normal","one")
        asked=self.chat.send(self.room,self.human,"question","two",target=self.ai)
        router=configure(self.chat,self.config)
        consumer=EventConsumer(self.store,"chat")
        result=await serve(consumer,router,max_events=20)
        self.assertEqual(result["state"],"idle")
        self.assertEqual(result["processed"],3)
        hist=self.chat.history(self.room,self.human)
        self.assertEqual(len(hist),3)
        self.assertEqual(hist[-1]["sender"],self.ai)
        self.assertEqual(hist[-1]["reply_to"],asked["seq"])
        self.assertEqual(len(self.store.usage()),1)
        reopened=Store(self.store.path)
        self.assertEqual((await serve(EventConsumer(reopened,"chat"),configure(Chat(reopened),self.config)))["processed"],0)
        self.assertEqual(len(reopened.usage()),1)

    async def test_idle_follow_stops_without_inference(self):
        stop=asyncio.Event()
        router=configure(self.chat,self.config)
        consumer=EventConsumer(self.store,"chat")
        task=asyncio.create_task(serve(consumer,router,follow=True,stop=stop,interval=.1))
        await asyncio.sleep(.15)
        stop.set()
        self.assertEqual((await task)["state"],"stopped")
        self.assertEqual(self.store.usage(),[])

    async def test_network_opt_in_and_identity_validation(self):
        config={"providers":{"real":{"kind":"compatible","endpoint":"https://example.invalid/v1/chat/completions","model":"test","key_env":"TEST_SECRET","max_tokens":128}},"bindings":{self.ai:"real"}}
        with self.assertRaises(PermissionError):
            configure(self.chat,config)
        with self.assertRaises(ValueError):
            configure(self.chat,{"providers":self.config["providers"],"bindings":{self.human:"mock"}})

    async def test_worker_respects_event_budget(self):
        self.chat.send(self.room,self.human,"first","one")
        self.chat.send(self.room,self.human,"second","two",target=self.ai)
        consumer=EventConsumer(self.store,"chat")
        router=configure(self.chat,self.config)
        result=await serve(consumer,router,max_events=1)
        self.assertEqual(result["state"],"limit")
        self.assertEqual(self.store.usage(),[])
        self.assertEqual((await serve(consumer,router,max_events=10))["state"],"idle")
        self.assertEqual(len(self.store.usage()),1)
