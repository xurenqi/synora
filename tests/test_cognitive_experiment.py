import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from synora.store import Store, Conflict
from synora.chat import Chat
from synora.cognition import CognitiveSpaces
from synora.cognitive_experiment import SharedStateExperiment
from synora.runtime import Reply

class Fake:
    model="simulated"
    def __init__(self,name,fn):
        self.name=name
        self.fn=fn
        self.calls=[]
    async def complete(self,messages):
        self.calls.append(messages)
        return Reply(self.fn(json.loads(messages[-1]["content"])),{})

class SharedStateTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.chat=Chat(Store(self.path/"chat.db"))
        self.a=self.chat.member("A","ai")
        self.b=self.chat.member("B","ai")
        self.spaces=CognitiveSpaces(self.chat,self.path/"private")
        self.spaces.provision(self.a)
        self.spaces.provision(self.b)
        self.cap=self.spaces.bind(self.a,"operator",writable=True)
        self.state=self.cap.create("state","unknown",{"value":0})
        self.evidence=self.spaces.record_evidence(self.a,"observation","Measured value: 7",source="synthetic-test")
        self.other=self.spaces.bind(self.b,"other",writable=True).create("state","other private data")
        def first(data):
            return json.dumps({"body":"tentative estimate","attrs":{"value":3}})
        def second(data):
            assert data["blocks"][0]["attrs"]["value"]==3
            assert data["blocks"][1]["kind"]=="evidence.observation"
            return json.dumps({"body":"updated estimate based on evidence","attrs":{"value":7}})
        self.one=Fake("one",first)
        self.two=Fake("two",second)
        self.exp=SharedStateExperiment(self.spaces,self.a,[self.one,self.two],{"p1":"one","p2":"two"})

    async def test_indirect_feedback_persistent_receipts_and_no_idle_inference(self):
        self.assertEqual(self.one.calls,[])
        first=self.exp.schedule("p1","propose estimate",self.state["id"],[],"a"*32)
        self.assertEqual(self.one.calls,[])
        result=await self.exp.step(first)
        self.assertEqual(result["status"],"applied")
        second=self.exp.schedule("p2","revise using observation",self.state["id"],[self.evidence["id"]],"b"*32)
        self.assertEqual(await self.exp.step(second),{"status":"applied","block":self.state["id"],"revision":3})
        self.assertEqual(self.cap.get(self.state["id"])["attrs"]["value"],7)
        self.assertEqual(self.cap.get(self.evidence["id"]),self.evidence)
        self.assertEqual([x["actor"] for x in self.cap.history(self.state["id"])],["model:operator","model:p1","model:p2"])
        self.assertNotIn("other private data",str(self.two.calls))
        self.assertEqual(len(self.one.calls),1)
        self.assertEqual(len(self.two.calls),1)
        reopened=SharedStateExperiment(self.spaces,self.a,[self.one,self.two],{"p1":"one","p2":"two"})
        self.assertEqual(reopened.schedule("p1","propose estimate",self.state["id"],[],"a"*32),first)
        self.assertEqual(await reopened.step(first),result)
        self.assertEqual(len(self.one.calls),1)
        self.assertEqual(len(reopened.store.usage()),2)
        self.assertEqual(self.chat.store.usage(),[])

    async def test_stale_before_call_and_binding_denial(self):
        seq=self.exp.schedule("p1","update",self.state["id"],[],"a"*32)
        self.cap.update(self.state["id"],1,body="changed")
        self.assertEqual(await self.exp.step(seq),{"status":"stale_before_call"})
        self.assertEqual(self.one.calls,[])
        with self.assertRaises(Conflict):
            self.exp.schedule("p1","changed request",self.state["id"],[],"a"*32)
        with self.assertRaises(KeyError):
            self.exp.schedule("p1","cross identity",self.state["id"],[self.other["id"]],"b"*32)
        with self.assertRaises(PermissionError):
            self.exp.schedule("p1","overwrite fact",self.evidence["id"],[],"b"*32)
        with self.assertRaises(PermissionError):
            self.exp.schedule("unknown","update",self.state["id"],[],"b"*32)
        with self.assertRaises(PermissionError):
            await self.exp.step(99999)

    async def test_stale_during_call_does_not_overwrite(self):
        entered=asyncio.Event()
        release=asyncio.Event()
        class Slow(Fake):
            async def complete(self,messages):
                self.calls.append(messages)
                entered.set()
                await release.wait()
                return Reply('{"body":"stale proposal","attrs":{}}',{})
        slow=Slow("slow",None)
        exp=SharedStateExperiment(self.spaces,self.a,[slow],{"p":"slow"})
        seq=exp.schedule("p","update",self.state["id"],[],"c"*32)
        task=asyncio.create_task(exp.step(seq))
        await asyncio.wait_for(entered.wait(),2)
        self.cap.update(self.state["id"],1,body="newer data")
        release.set()
        self.assertEqual(await task,{"status":"stale_after_call"})
        self.assertEqual(self.cap.get(self.state["id"])["body"],"newer data")
        self.assertEqual(await exp.step(seq),{"status":"stale_after_call"})
        self.assertEqual(len(slow.calls),1)

    async def test_invalid_output_and_no_change(self):
        bad=Fake("bad",lambda data:'{"body":"bad","attrs":{},"actor":"external:fake"}')
        no=Fake("no",lambda data:'{"no_change":true}')
        exp=SharedStateExperiment(self.spaces,self.a,[bad,no],{"bad":"bad","no":"no"})
        first=exp.schedule("bad","update",self.state["id"],[],"d"*32)
        self.assertEqual(await exp.step(first),{"status":"invalid_proposal"})
        second=exp.schedule("no","update",self.state["id"],[],"e"*32)
        self.assertEqual(await exp.step(second),{"status":"no_change"})
        self.assertEqual(self.cap.get(self.state["id"]),self.state)
        self.assertEqual(len(exp.store.usage()),2)
