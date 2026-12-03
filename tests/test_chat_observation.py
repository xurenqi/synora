import json
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from synora.chat import Chat
from synora.chat_observation import ChatObservationQueue
from synora.chat_activation import Activation, CONSUMER
from synora.chat_worker import configure, serve, read_source_policy
from synora.cognition import CognitiveSpaces
from synora.events import EventConsumer
from synora.feedback import FeedbackWorker
from synora.private_chat import PrivateChat
from synora.runtime import Reply
from synora.store import Store, Conflict

class Provider:
    model="fixture"
    max_tokens=128
    def __init__(self,name):
        self.name=name
        self.requests=[]
        self.fail=False
    async def complete(self,messages):
        self.requests.append(messages)
        if self.fail:raise TimeoutError("fixture")
        data=json.loads(messages[-1]["content"])
        return Reply(json.dumps({"body":data["blocks"][1]["body"],"attrs":{}}),
                     {"prompt_tokens":30,"completion_tokens":10,"total_tokens":40})

class ChatObservationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.chat=Chat(Store(self.root/"chat.db"))
        self.human=self.chat.member("Human")
        self.other=self.chat.member("Other human")
        self.ai=self.chat.member("AI","ai")
        self.room=self.chat.room("Approved",[self.human,self.other,self.ai])
        self.other_room=self.chat.room("Other",[self.human,self.ai])
        self.spaces=CognitiveSpaces(self.chat,self.root/"private")
        self.spaces.provision(self.ai)
        self.cap=self.spaces.bind(self.ai,"operator",writable=True)
        self.target=self.cap.create("state","initial")
        self.a,self.b=Provider("a"),Provider("b")
        self.private=PrivateChat(self.chat,{self.ai:"a"},{"a":self.a,"b":self.b},
                       {"root":str(self.root/"private"),"rooms":{}})
        self.feedback={"identity":self.ai,"principals":{"a":"a","b":"b"},
                       "targets":[self.target["id"]],"reads":[]}
        self.worker=FeedbackWorker(self.private,self.feedback)
        self.old=self.message("historical")
        self.policy={"after_chat_event":self.old,"room":self.room,"human":self.human,
                     "target":self.target["id"],"principals":["a","b"],"max_input_bytes":8192,
                     "max_output_tokens":128,"ttl_seconds":3600,"max_pending":4,"max_message_bytes":2048}
        self.queue=ChatObservationQueue(self.chat,self.worker,self.policy)

    def message(self,body,*,room=None,sender=None,target=True):
        m=self.chat.send(room or self.room,sender or self.human,body,"r-"+str(len(self.chat.store.events())),
                         target=self.ai if target else None)
        return next(e["seq"] for e in self.chat.store.events()
                    if e["topic"]=="chat.message" and e["payload"]["message_seq"]==m["seq"])

    def reopen(self):
        self.worker=FeedbackWorker(self.private,self.feedback)
        self.queue=ChatObservationQueue(self.chat,self.worker,self.policy)

    async def drain(self,worker=None):
        worker=worker or self.worker
        for _ in range(100):
            if await worker.poll() is None:return
        self.fail("feedback queue did not drain")

    def counts(self):
        with self.worker.experiment.store.transaction(write=False) as db:
            return tuple(db.execute("SELECT count(*) FROM "+t).fetchone()[0]
                         for t in ("chat_observation_intake","observation_admissions","cognitive_experiments","usage"))

    async def test_explicit_source_restart_and_dynamic_read(self):
        first=self.message("I prefer tea")
        second=self.message("I prefer coffee now")
        self.message("unselected")
        a=self.queue.capture(first);b=self.queue.capture(second)
        self.assertEqual((a["status"],b["status"]),("pending","pending"))
        self.assertEqual(self.counts(),(2,0,0,0))
        self.reopen()
        first_admission=self.queue.drain_one()
        self.assertEqual(first_admission["principal"],"a")
        self.assertIsNone(self.queue.drain_one())
        self.assertEqual(self.queue.capture(first),first_admission)
        await self.drain()
        self.assertIn("I prefer tea",self.cap.get(self.target["id"])["body"])
        self.reopen()
        second_admission=self.queue.drain_one()
        self.assertEqual(second_admission["principal"],"b")
        await self.drain()
        self.assertIn("I prefer coffee now",self.cap.get(self.target["id"])["body"])
        self.assertIn("I prefer tea",json.loads(self.b.requests[0][-1]["content"])["blocks"][0]["body"])
        self.assertEqual(self.counts(),(2,2,2,2))
        self.assertEqual(len(self.cap.list(kind="evidence.observation")),2)
        self.assertTrue(all(x["revision"]==1 for x in self.cap.list(kind="evidence.observation")))
        self.assertIsNone(self.queue.drain_one())
        await self.drain()
        self.assertEqual((len(self.a.requests),len(self.b.requests)),(1,1))

    async def test_reject_wrong_room_sender_ai_broadcast_history_and_replay(self):
        for seq in (self.old,self.message("other room",room=self.other_room),
                    self.message("other speaker",sender=self.other),
                    self.message("AI content",sender=self.ai,target=False),
                    self.message("broadcast",target=False)):
            self.assertEqual(self.queue.capture(seq)["status"],"ignored")
        first=self.message("original")
        event=self.chat.store.events(after=first-1,limit=1)[0]
        fake=self.chat.store.emit(event["topic"],event["payload"],event["actor"])
        self.assertEqual(self.queue.capture(fake)["reason"],"not_original_chat_event")
        newer=self.message("newer")
        self.assertEqual(self.queue.capture(newer)["status"],"pending")
        self.assertEqual(self.queue.capture(first)["reason"],"out_of_order_source")
        self.assertEqual(self.counts(),(1,0,0,0))

    async def test_concurrent_capture_deduplicates_and_bounds_pending(self):
        first=self.message("concurrent")
        with ThreadPoolExecutor(max_workers=6) as pool:
            receipts=list(pool.map(self.queue.capture,[first]*6))
        self.assertTrue(all(r==receipts[0] for r in receipts))
        for i in range(3):self.assertEqual(self.queue.capture(self.message("queued "+str(i)))["status"],"pending")
        extra=self.message("capacity")
        self.assertEqual(self.queue.capture(extra),{"status":"deferred","reason":"intake_capacity"})
        self.assertEqual(self.counts(),(4,0,0,0))
        self.queue.drain_one()
        self.assertEqual(self.queue.capture(extra)["status"],"pending")

    async def test_dynamic_read_cannot_be_used_by_manual_feedback_or_unconfigured_worker(self):
        seq=self.message("selected")
        self.queue.capture(seq)
        evidence=self.cap.list(kind="evidence.observation")[0]
        with self.assertRaises(PermissionError):
            self.worker.schedule({"principal":"a","goal":"read","target":self.target["id"],
                                  "reads":[evidence["id"]],"request_key":"a"*32})
        admitted=self.queue.drain_one()
        plain=FeedbackWorker(self.private,self.feedback)
        await self.drain(plain)
        self.assertEqual(plain.status(admitted["feedback_event"])["receipt"],
                         {"status":"outside_scope_before_call"})
        self.assertEqual(self.counts(),(1,1,1,0))
        self.assertEqual(self.cap.get(self.target["id"])["body"],"initial")

    async def test_expiry_membership_revocation_and_policy_change(self):
        first=self.message("expired")
        self.queue.capture(first)
        with patch("synora.chat_observation.time.time",return_value=time.time()+3601):
            self.assertEqual(self.queue.drain_one()["status"],"expired")
        second=self.message("policy changed")
        self.queue.capture(second)
        changed=ChatObservationQueue(self.chat,self.worker,{**self.policy,"ttl_seconds":1800})
        self.assertEqual(changed.drain_one()["status"],"revoked")
        self.reopen()
        third=self.message("revoked after admission")
        self.queue.capture(third)
        admitted=self.queue.drain_one()
        self.chat.remove_member(self.room,self.human)
        await self.drain()
        self.assertEqual(self.worker.status(admitted["feedback_event"])["receipt"],
                         {"status":"outside_scope_before_call"})
        self.assertEqual(self.counts(),(3,1,1,0))

    async def test_uncertain_feedback_preserves_pending_across_restart(self):
        self.a.fail=True
        first=self.message("first");second=self.message("second")
        self.queue.capture(first);self.queue.capture(second)
        admitted=self.queue.drain_one()
        await self.drain()
        self.assertEqual(self.worker.status(admitted["feedback_event"])["delivery"],"uncertain")
        self.reopen()
        self.assertIsNone(self.queue.drain_one())
        self.assertEqual(self.queue.capture(second)["status"],"pending")
        await self.drain()
        self.assertEqual((len(self.a.requests),len(self.b.requests)),(1,0))
        self.assertEqual(self.counts()[:3],(2,1,1))

    async def test_bounded_snapshot_and_message(self):
        huge=self.message("x"*2049)
        self.assertEqual(self.queue.capture(huge)["reason"],"message_too_large")
        narrow=ChatObservationQueue(self.chat,self.worker,{**self.policy,"max_input_bytes":32})
        seq=self.message("small")
        narrow.capture(seq)
        self.assertEqual(narrow.drain_one()["reason"],"snapshot_budget")
        self.assertEqual(self.counts(),(1,0,0,0))

    async def test_worker_loop_opt_in_only(self):
        first=self.message("selected")
        self.message("not selected")
        self.queue.capture(first)
        cfg={"providers":{"a":{"kind":"mock"},"b":{"kind":"mock"}},
             "bindings":{self.ai:"a"},"cognition":{"root":str(self.root/"private"),"rooms":{}},
             "feedback":self.feedback}
        consumer=EventConsumer(self.chat.store,CONSUMER)
        Activation(self.chat.store).initialize(consumer,cfg)
        with patch("synora.chat_worker.MockProvider",side_effect=[self.a,self.b]):
            router=configure(self.chat,cfg)
        await serve(consumer,router,max_events=30)
        self.assertEqual(self.counts(),(1,0,0,0))
        router.chat_observations=ChatObservationQueue(self.chat,router.feedback,self.policy)
        await serve(consumer,router,max_events=30)
        self.assertEqual(self.counts(),(1,1,1,1))
        self.assertEqual(len(self.a.requests),1)
        await serve(consumer,router,max_events=30)
        self.assertEqual(len(self.a.requests),1)

    async def test_policy_file_protection(self):
        path=self.root/"policy.json"
        path.write_text(json.dumps(self.policy))
        self.assertEqual(read_source_policy(path,protected=False),self.policy)
        with self.assertRaises(PermissionError):
            read_source_policy(path,protected=True)
        link=self.root/"link.json";link.symlink_to(path)
        with self.assertRaises(OSError):
            read_source_policy(link,protected=False)
