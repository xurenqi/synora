import asyncio
from pathlib import Path
import tempfile
import unittest
from synora import Store, Conflict, Runtime
from synora.runtime import Reply
from synora.calls import normalize_usage
from synora.events import EventConsumer
from synora.worker import EventRunner

class Provider:
    name="test"
    model="synthetic"
    def __init__(self):
        self.calls=0
        self.fail=False
    async def complete(self,messages):
        self.calls+=1
        await asyncio.sleep(0)
        if self.fail:
            raise TimeoutError("synthetic failure")
        return Reply("answer",{"prompt_tokens":100,"completion_tokens":10,
            "total_tokens":110,"prompt_cache_hit_tokens":80,"prompt_cache_miss_tokens":20})

class CallTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"db.sqlite"
        self.store=Store(self.path)
        self.runtime=Runtime(self.store)
        self.provider=Provider()
        self.runtime.register_provider(self.provider)
        self.seq=self.store.emit("message",{})
        self.messages=[{"role":"user","content":"hello"}]

    async def test_duplicate_reopen_and_changed_payload(self):
        first=await self.runtime.respond("test",self.messages,event_seq=self.seq)
        second_runtime=Runtime(Store(self.path))
        second_runtime.register_provider(self.provider)
        self.assertEqual(first,await second_runtime.respond("test",self.messages,event_seq=self.seq))
        self.assertEqual(self.provider.calls,1)
        self.assertEqual(len(self.store.usage()),1)
        self.assertEqual(self.store.usage()[0]["tokens"]["normalized"]["cache_hit_ratio"],.8)
        with self.assertRaises(Conflict):
            await second_runtime.respond("test",[{"role":"user","content":"changed"}],event_seq=self.seq)

    async def test_concurrent_calls(self):
        results=await asyncio.gather(*[self.runtime.respond("test",self.messages,event_seq=self.seq)
                                      for _ in range(2)],return_exceptions=True)
        self.assertEqual(self.provider.calls,1)
        self.assertEqual(sum(isinstance(r,Conflict) for r in results),1)

    async def test_uncertain_no_resend(self):
        self.provider.fail=True
        with self.assertRaises(TimeoutError):
            await self.runtime.respond("test",self.messages,event_seq=self.seq)
        self.assertEqual(self.runtime.calls.status(self.seq,"test")["status"],"uncertain")
        self.provider.fail=False
        with self.assertRaises(Conflict):
            await self.runtime.respond("test",self.messages,event_seq=self.seq)
        self.assertEqual(self.provider.calls,1)

    async def test_distinct_explicit_slots(self):
        await self.runtime.respond("test",self.messages,event_seq=self.seq)
        await self.runtime.respond("test",self.messages,event_seq=self.seq,slot="interpretation")
        self.assertEqual(self.provider.calls,2)

    async def test_event_runner_no_inference_without_handler(self):
        runner=EventRunner(EventConsumer(self.store,"main"),{})
        self.assertEqual((await runner.step())["receipt"],{"skipped":True})
        self.assertIsNone(await runner.step())
        self.assertEqual(self.provider.calls,0)

    async def test_event_runner_failed_handler_not_replayed(self):
        async def handler(event):
            raise RuntimeError("synthetic")
        consumer=EventConsumer(self.store,"failure")
        runner=EventRunner(consumer,{"message":handler})
        with self.assertRaises(RuntimeError):
            await runner.step()
        self.assertEqual(consumer.status()["delivery"]["status"],"uncertain")
        self.assertIsNone(await runner.step())

    async def test_cache_normalization(self):
        self.assertEqual(normalize_usage({"prompt_tokens":10,
            "prompt_tokens_details":{"cached_tokens":7}})["cache_hit_ratio"],.7)
        self.assertIsNone(normalize_usage({"prompt_tokens":10})["cache_hit_ratio"])
        self.assertIsNone(normalize_usage({"prompt_tokens":10,"prompt_cache_hit_tokens":11})["cache_hit_ratio"])
        self.assertIsNone(normalize_usage({"prompt_tokens":0,"prompt_cache_hit_tokens":0})["cache_hit_ratio"])
