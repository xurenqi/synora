import copy
import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from synora.chat import Chat
from synora.cognition import CognitiveSpaces
from synora.feedback import FeedbackWorker
from synora.observation_admission import ObservationAdmission
from synora.private_chat import PrivateChat
from synora.runtime import Reply
from synora.store import Store, Conflict

class FixtureProvider:
    model="fixture"
    max_tokens=128
    def __init__(self,name):
        self.name=name
        self.requests=[]
        self.fail=False
    async def complete(self,messages):
        self.requests.append(json.loads(messages[-1]["content"]))
        if self.fail:raise TimeoutError("fixture")
        observation=self.requests[-1]["blocks"][1]
        return Reply(json.dumps({"body":observation["body"],"attrs":{}}),{"prompt_tokens":20,"completion_tokens":10,"total_tokens":30})

class AdmissionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        root=Path(d.name)
        self.root=root
        self.chat=Chat(Store(root/"chat.db"))
        self.ai=self.chat.member("AI","ai")
        self.spaces=CognitiveSpaces(self.chat,root/"private")
        self.spaces.provision(self.ai)
        self.cap=self.spaces.bind(self.ai,"operator",writable=True)
        self.target=self.cap.create("state","initial")
        self.old=self.observe("old")
        self.floor=self.seq(self.old)
        self.one=self.observe("first")
        self.two=self.observe("second")
        self.unapproved=self.observe("not selected")
        self.other=self.observe("wrong source",source="unapproved")
        self.receipt=self.spaces.record_evidence(self.ai,"action_receipt","not observation",source="sensor")
        self.a=FixtureProvider("a")
        self.b=FixtureProvider("b")
        self.private=PrivateChat(self.chat,{self.ai:"a"},{"a":self.a,"b":self.b},
            {"root":str(root/"private"),"rooms":{}})
        self.config={"identity":self.ai,"principals":{"left":"a","right":"b"},
                     "targets":[self.target["id"]],"reads":[b["id"] for b in (self.old,self.one,self.two,self.other,self.receipt)]}
        self.worker=FeedbackWorker(self.private,self.config)
        self.policy={"after_event":self.floor,"sources":["sensor"],"target":self.target["id"],
                     "principals":["left","right"],"max_input_bytes":4096,"max_output_tokens":128}
        self.admission=ObservationAdmission(self.worker,self.policy)

    def observe(self,body,source="sensor"):
        return self.spaces.record_evidence(self.ai,"observation",body,source=source)

    def seq(self,block):
        return next(e["seq"] for e in self.cap.events() if e["topic"]=="block.changed" and e["payload"]["id"]==block["id"])

    async def drain(self):
        for _ in range(100):
            if await self.worker.poll() is None:return
        self.fail("queue did not drain")

    async def test_exact_source_once_and_balanced_selection(self):
        one=self.admission.admit(self.seq(self.one))
        self.assertEqual(one["principal"],"left")
        self.assertEqual(self.admission.admit(self.seq(self.one)),one)
        self.assertEqual(self.admission.admit(self.seq(self.two))["status"],"deferred")
        self.assertEqual(self.a.requests+self.b.requests,[])
        await self.drain()
        self.assertEqual(self.cap.get(self.target["id"])["body"],"first")
        two=self.admission.admit(self.seq(self.two))
        self.assertEqual(two["principal"],"right")
        await self.drain()
        self.assertEqual(self.cap.get(self.target["id"])["body"],"second")
        self.assertEqual(self.b.requests[0]["blocks"][0]["body"],"first")
        self.assertEqual(self.cap.get(self.one["id"]),self.one)
        self.assertEqual(self.cap.get(self.two["id"]),self.two)
        self.assertEqual(self.admission.admit(self.seq(self.one)),one)
        reopened=ObservationAdmission(FeedbackWorker(self.private,self.config),self.policy)
        self.assertEqual(reopened.admit(self.seq(self.two)),two)
        await self.drain()
        self.assertEqual((len(self.a.requests),len(self.b.requests)),(1,1))
        self.assertEqual(self.chat.store.usage(),[])

    async def test_history_source_and_scope_refusals(self):
        for block,reason in ((self.old,"historical_event"),(self.unapproved,"outside_approved_read_scope"),
                             (self.other,"not_approved_observation"),(self.receipt,"invalid_observation_provenance")):
            self.assertEqual(self.admission.admit(self.seq(block)),{"status":"ignored","reason":reason})
        self.assertEqual(self.admission.admit(self.seq(self.target))["status"],"ignored")
        await self.drain()
        self.assertEqual(self.a.requests+self.b.requests,[])

    async def test_forged_duplicate_event_does_not_amplify(self):
        store=self.worker.experiment.store
        history_replay=store.emit("block.changed",{"id":self.old["id"],"revision":1},"external:sensor")
        self.assertEqual(self.admission.admit(history_replay),{"status":"ignored","reason":"historical_event"})
        early_duplicate=store.emit("block.changed",{"id":self.one["id"],"revision":1},"external:sensor")
        self.assertEqual(self.admission.admit(early_duplicate),{"status":"ignored","reason":"not_original_observation_event"})
        first=self.admission.admit(self.seq(self.one))
        duplicate=store.emit("block.changed",{"id":self.one["id"],"revision":1},"external:sensor")
        self.assertEqual(self.admission.admit(duplicate),first)
        fake=store.emit("block.changed",{"id":self.target["id"],"revision":1},"external:sensor")
        self.assertEqual(self.admission.admit(fake)["status"],"ignored")
        await self.drain()
        self.assertEqual(len(self.a.requests),1)

    async def test_concurrent_admission_is_atomic(self):
        source=self.seq(self.one)
        with ThreadPoolExecutor(max_workers=6) as pool:
            receipts=list(pool.map(self.admission.admit,[source]*6))
        self.assertTrue(all(r==receipts[0] for r in receipts))
        with self.worker.experiment.store.transaction(write=False) as db:
            self.assertEqual(db.execute("select count(*) from observation_admissions").fetchone()[0],1)
            self.assertEqual(db.execute("select count(*) from cognitive_experiments").fetchone()[0],1)
        await self.drain()
        self.assertEqual(len(self.a.requests),1)

    async def test_budget_refusal_does_not_reserve_or_enqueue(self):
        for changes in ({"max_output_tokens":127},{"principals":["left","missing"]},{"max_input_bytes":0}):
            with self.assertRaises((ValueError,PermissionError)):
                ObservationAdmission(self.worker,{**self.policy,**changes})
        tiny=ObservationAdmission(self.worker,{**self.policy,"max_input_bytes":20})
        with self.assertRaises(ValueError):
            tiny.admit(self.seq(self.one))
        with self.worker.experiment.store.transaction(write=False) as db:
            self.assertEqual(db.execute("select count(*) from observation_admissions").fetchone()[0],0)
            self.assertEqual(db.execute("select count(*) from cognitive_experiments").fetchone()[0],0)
        self.assertEqual(self.admission.admit(self.seq(self.one))["status"],"admitted")

    async def test_uncertain_does_not_repeat_or_fan_out(self):
        self.a.fail=True
        first=self.admission.admit(self.seq(self.one))
        await self.drain()
        self.assertEqual(self.worker.status(first["feedback_event"])["delivery"],"uncertain")
        self.assertEqual(self.admission.admit(self.seq(self.one)),first)
        self.assertEqual(self.admission.admit(self.seq(self.two))["status"],"deferred")
        await self.drain()
        self.assertEqual((len(self.a.requests),len(self.b.requests)),(1,0))

    async def test_manual_pending_feedback_is_not_bypassed(self):
        self.worker.schedule({"principal":"left","goal":"fixture","target":self.target["id"],
                              "reads":[self.one["id"]],"request_key":"f"*32})
        self.assertEqual(self.admission.admit(self.seq(self.two))["status"],"deferred")
        await self.drain()
        self.assertEqual(self.admission.admit(self.seq(self.two))["status"],"admitted")

    async def test_trusted_cli_only_admits_and_never_calls_gateway(self):
        from synora.chat_activation import Activation, CONSUMER
        from synora.events import EventConsumer
        config={"providers":{name:{"kind":"shared","model":name,"socket":str(self.root/name/"provider.sock"),"max_tokens":128}
                             for name in ("a","b")},
                "bindings":{self.ai:"a"},"cognition":{"root":str(self.root/"private"),"rooms":{}},
                "feedback":self.config}
        # Deliberately nonexistent sockets/grant: admission must not call either model.
        cfg=self.root/"worker.json";cfg.write_text(json.dumps(config))
        policy=self.root/"policy.json";policy.write_text(json.dumps(self.policy))
        Activation(self.chat.store).initialize(EventConsumer(self.chat.store,CONSUMER),config)
        base=[sys.executable,"-B","-m","synora.chat_worker","--db",str(self.chat.store.path),"--config",str(cfg),
              "--allow-network","--live-grant",str(self.root/"no-grant")]
        def run(*args):return subprocess.run(base+list(args),capture_output=True,text=True,timeout=15)
        args=["--feedback-observation",str(self.seq(self.one)),"--observation-policy",str(policy)]
        first=run(*args)
        self.assertEqual(first.returncode,0,first.stderr)
        result=json.loads(first.stdout)
        self.assertEqual(result["status"],"admitted")
        again=run(*args)
        self.assertEqual(again.returncode,0,again.stderr)
        self.assertEqual(json.loads(again.stdout),result)
        self.assertEqual(run("--feedback-observation",str(self.seq(self.two))).returncode,2)
        self.assertEqual(self.worker.experiment.store.usage(),[])
        self.assertEqual(self.worker.status(result["feedback_event"])["delivery"],"queued")
