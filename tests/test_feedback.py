import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from synora.chat import Chat
from synora.chat_worker import configure, serve
from synora.cognition import CognitiveSpaces
from synora.cognitive_experiment import SharedStateExperiment
from synora.events import EventConsumer
from synora.feedback import FeedbackWorker
from synora.private_chat import PrivateChat
from synora.runtime import Reply
from synora.store import Conflict, Store

class Fake:
    model="fixture"
    def __init__(self,name,answer):
        self.name=name
        self.answer=answer
        self.requests=[]
    async def complete(self,messages):
        data=json.loads(messages[-1]["content"])
        self.requests.append(data)
        return Reply(self.answer(data),{"prompt_tokens":10,"completion_tokens":5,"total_tokens":15})

class FeedbackTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.chat=Chat(Store(self.root/"chat.db"))
        self.identity=self.chat.member("Participant","ai")
        self.other=self.chat.member("Other","ai")
        self.spaces=CognitiveSpaces(self.chat,self.root/"private")
        self.spaces.provision(self.identity)
        self.spaces.provision(self.other)
        self.cap=self.spaces.bind(self.identity,"operator",writable=True)
        self.state=self.cap.create("state","initial",{"value":0})
        self.evidence=self.spaces.record_evidence(self.identity,"observation","Measured 7",source="fixture")
        self.secret=self.spaces.bind(self.other,"operator",writable=True).create("state","OTHER_PRIVATE")
        self.one=Fake("one",lambda data:json.dumps({"body":"estimate","attrs":{"value":3}}))
        def second(data):
            self.assertEqual(data["blocks"][0]["attrs"]["value"],3)
            self.assertEqual(data["blocks"][1]["kind"],"evidence.observation")
            return json.dumps({"body":"corrected","attrs":{"value":7}})
        self.two=Fake("two",second)
        self.private=PrivateChat(self.chat,{self.identity:"one"},{"one":self.one,"two":self.two},
                                 {"root":str(self.root/"private"),"rooms":{}})
        self.config={"identity":self.identity,"principals":{"a":"one","b":"two"},
                     "targets":[self.state["id"]],"reads":[self.evidence["id"]]}
        self.worker=FeedbackWorker(self.private,self.config)

    def request(self,principal="a",key="a"*32,reads=None,**changes):
        return {"principal":principal,"goal":"update estimate","target":self.state["id"],
                "reads":reads or [],"request_key":key,**changes}

    async def drain(self,worker=None):
        worker=worker or self.worker
        for _ in range(40):
            if await worker.poll() is None:
                return
        self.fail("private queue did not become idle")

    async def test_explicit_bidirectional_eligible_steps_and_no_idle_calls(self):
        await self.drain()
        self.assertEqual(len(self.one.requests)+len(self.two.requests),0)
        first=self.worker.schedule(self.request())
        self.assertEqual(len(self.one.requests),0)
        await self.drain()
        self.assertEqual(self.cap.get(self.state["id"])["attrs"]["value"],3)
        self.assertEqual(len(self.two.requests),0)
        second=self.worker.schedule(self.request("b","b"*32,[self.evidence["id"]]))
        await self.drain()
        self.assertEqual(self.cap.get(self.state["id"])["attrs"]["value"],7)
        self.assertEqual(self.cap.get(self.evidence["id"]),self.evidence)
        self.assertNotIn("OTHER_PRIVATE",str(self.two.requests))
        reopened=FeedbackWorker(self.private,self.config)
        self.assertEqual(reopened.schedule(self.request()),first)
        self.assertEqual(reopened.schedule(self.request("b","b"*32,[self.evidence["id"]])),second)
        await self.drain(reopened)
        self.assertEqual((len(self.one.requests),len(self.two.requests)),(1,1))
        self.assertEqual(reopened.status(first)["receipt"]["revision"],2)
        self.assertEqual(reopened.status(second)["receipt"]["revision"],3)
        self.assertEqual(reopened.status(first)["delivery"],"done")
        self.assertEqual(len(reopened.experiment.store.usage()),2)
        self.assertEqual(self.chat.store.usage(),[])
        self.assertEqual([r["actor"] for r in self.cap.history(self.state["id"])],
                         ["model:operator","model:a","model:b"])

    async def test_scope_and_stale_version(self):
        for req in (self.request(target=self.evidence["id"]),
                    self.request(reads=[self.secret["id"]]),
                    self.request(principal="unknown")):
            with self.assertRaises(PermissionError):
                self.worker.schedule(req)
        self.worker.schedule(self.request())
        self.cap.update(self.state["id"],1,body="newer")
        await self.drain()
        self.assertEqual(self.one.requests,[])
        self.assertEqual(self.cap.get(self.state["id"])["body"],"newer")

    async def test_old_experiments_never_replayed_and_key_collision_denied(self):
        legacy=SharedStateExperiment(self.spaces,self.identity,[self.one],{"a":"one"})
        old=legacy.schedule(**self.request())
        await self.drain()
        self.assertEqual(self.one.requests,[])
        with self.assertRaises(Conflict):
            self.worker.schedule(self.request())
        with self.assertRaises(Conflict):
            await self.worker.experiment.step(old)

    async def test_unavailable_no_call_and_no_implicit_retry(self):
        async def unavailable(name):
            return False
        worker=FeedbackWorker(self.private,self.config,ready=unavailable)
        seq=worker.schedule(self.request())
        self.assertEqual(worker.status(seq)["delivery"],"queued")
        await self.drain(worker)
        self.assertEqual(self.one.requests,[])
        self.assertEqual(worker.status(seq)["receipt"],{"status":"unavailable_before_call"})
        self.assertEqual(await worker.experiment.step(seq),{"status":"unavailable_before_call"})
        await self.drain(FeedbackWorker(self.private,self.config))
        self.assertEqual(self.one.requests,[])

    async def test_worker_integration_explicit_only(self):
        config={"providers":{"one":{"kind":"mock"},"two":{"kind":"mock"}},
                "bindings":{self.identity:"one"},
                "cognition":{"root":str(self.root/"private"),"rooms":{}},
                "feedback":self.config}
        with patch("synora.chat_worker.MockProvider",side_effect=[self.one,self.two]):
            router=configure(self.chat,config)
        consumer=EventConsumer(self.chat.store,"fixture-chat")
        await serve(consumer,router,max_events=30)
        self.assertEqual(self.one.requests,[])
        router.feedback.schedule(self.request())
        await serve(consumer,router,max_events=30)
        self.assertEqual(len(self.one.requests),1)
        self.assertEqual(len(self.two.requests),0)
        self.assertEqual(self.cap.get(self.state["id"])["attrs"]["value"],3)

    async def test_uncertain_feedback_does_not_resend(self):
        class Failed(Fake):
            async def complete(self,messages):
                self.requests.append(messages)
                raise TimeoutError("fixture")
        failed=Failed("one",None)
        private=PrivateChat(self.chat,{self.identity:"one"},{"one":failed,"two":self.two},
                            {"root":str(self.root/"private"),"rooms":{}})
        worker=FeedbackWorker(private,self.config)
        seq=worker.schedule(self.request())
        await self.drain(worker)
        self.assertEqual(worker.status(seq)["delivery"],"uncertain")
        self.assertIsNone(worker.status(seq)["receipt"])
        await self.drain(FeedbackWorker(private,self.config))
        self.assertEqual(len(failed.requests),1)
        self.assertEqual(self.cap.get(self.state["id"]),self.state)

    async def test_shared_gateway_transport_is_structured_and_not_rebound(self):
        from synora.shared_model_gateway import SharedGatewayProvider
        ds=SharedGatewayProvider("one","deepseek-fixture",self.root/"ds"/"provider.sock",max_tokens=128)
        qw=SharedGatewayProvider("two","qwen-fixture",self.root/"qw"/"provider.sock",max_tokens=128)
        private=PrivateChat(self.chat,{self.identity:"one"},{"one":ds,"two":qw},
                            {"root":str(self.root/"private"),"rooms":{}})
        readiness=[]
        async def ready(name):
            readiness.append(name)
            return True
        sent=[]
        def fake_request(path,data):
            sent.append((path,data))
            state=json.loads(data["messages"][-1]["content"])["blocks"][0]
            return {"choices":[{"message":{"content":json.dumps({"body":"updated","attrs":{"value":state["attrs"]["value"]+1}})}}],
                    "usage":{"prompt_tokens":20,"completion_tokens":10,"total_tokens":30}}
        worker=FeedbackWorker(private,self.config,ready=ready)
        with patch("synora.shared_model_gateway.request",side_effect=fake_request):
            worker.schedule(self.request("b","c"*32))
            await self.drain(worker)
            worker.schedule(self.request("a","d"*32))
            await self.drain(worker)
        self.assertEqual(readiness,["two","one"])
        self.assertEqual([p for p,_ in sent],[qw.path,ds.path])
        self.assertTrue(all(x["structured"] is True and x["max_tokens"]==128 for _,x in sent))
        self.assertNotEqual(sent[0][1]["id"],sent[1][1]["id"])
        self.assertFalse(ds.structured)
        self.assertFalse(qw.structured)
        self.assertEqual(self.cap.get(self.state["id"])["attrs"]["value"],2)
        self.assertEqual(len(worker.experiment.store.usage()),2)

    async def test_trusted_cli_schedule_status_and_activation_fence(self):
        import subprocess
        import sys
        cfg={"providers":{"one":{"kind":"mock"},"two":{"kind":"mock"}},
             "bindings":{self.identity:"one"},
             "cognition":{"root":str(self.root/"private"),"rooms":{}},
             "feedback":self.config}
        configfile=self.root/"worker.json"
        requestfile=self.root/"request.json"
        configfile.write_text(json.dumps(cfg))
        requestfile.write_text(json.dumps(self.request()))
        base=[sys.executable,"-B","-m","synora.chat_worker","--db",str(self.chat.store.path),"--config",str(configfile)]
        def invoke(*args):
            return subprocess.run(base+list(args),capture_output=True,text=True,timeout=15)
        init=invoke("--initialize")
        self.assertEqual(init.returncode,0,init.stderr)
        scheduled=invoke("--feedback-request",str(requestfile))
        self.assertEqual(scheduled.returncode,0,scheduled.stderr)
        seq=json.loads(scheduled.stdout)["event_seq"]
        queued=invoke("--feedback-status",str(seq))
        self.assertEqual(queued.returncode,0,queued.stderr)
        self.assertEqual(json.loads(queued.stdout)["delivery"],"queued")
        self.assertEqual(self.worker.experiment.store.usage(),[])
        ran=invoke("--max-events","30")
        self.assertEqual(ran.returncode,0,ran.stderr)
        status=invoke("--feedback-status",str(seq))
        self.assertEqual(status.returncode,0,status.stderr)
        self.assertEqual(json.loads(status.stdout)["receipt"],{"status":"invalid_proposal"})
        self.assertEqual(len(self.worker.experiment.store.usage()),1)
        cfg["feedback"]["principals"]={"a":"two"}
        configfile.write_text(json.dumps(cfg))
        self.assertNotEqual(invoke("--feedback-status",str(seq)).returncode,0)
