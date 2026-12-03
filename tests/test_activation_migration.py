import copy
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from synora.activation_migration import activation_lock, transition_feedback
from synora.chat import Chat
from synora.chat_activation import Activation, CONSUMER
from synora.chat_worker import configure, serve
from synora.cognition import CognitiveSpaces
from synora.events import EventConsumer
from synora.store import Conflict, Store

class MigrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/"chat.db"
        self.store=Store(self.path)
        self.chat=Chat(self.store)
        self.human=self.chat.member("Human")
        self.ai=self.chat.member("AI","ai")
        self.room=self.chat.room("Room",[self.human,self.ai])
        self.spaces=CognitiveSpaces(self.chat,self.root/"private")
        self.spaces.provision(self.ai)
        self.cap=self.spaces.bind(self.ai,"operator",writable=True)
        self.state=self.cap.create("state","initial")
        self.evidence=self.spaces.record_evidence(self.ai,"observation","fixture",source="test")
        self.old={"providers":{"one":{"kind":"mock"},"two":{"kind":"mock"}},
                  "bindings":{self.ai:"one"},"cognition":{"root":str(self.root/"private"),"rooms":{}}}
        self.new={**copy.deepcopy(self.old),"feedback":{"identity":self.ai,"principals":{"a":"one","b":"two"},
                  "targets":[self.state["id"]],"reads":[self.evidence["id"]]}}
        self.activation=Activation(self.store)
        self.consumer=EventConsumer(self.store,CONSUMER)
        self.chat.send(self.room,self.human,"historical","old",target=self.ai)
        self.activation.initialize(self.consumer,self.old)

    def snapshot(self):
        with self.store.transaction(write=False) as db:
            return {name:[tuple(r) for r in db.execute("SELECT * FROM "+name)]
                    for name in ("events","event_consumers","event_deliveries","chat_messages","chat_activation")}

    async def test_enable_disable_preserves_history_and_chat_usage(self):
        self.chat.send(self.room,self.human,"new","new",target=self.ai)
        router=configure(self.chat,self.old)
        await serve(self.consumer,router,max_events=30)
        prior=self.snapshot()
        private=router.private.runtimes[self.ai].store
        usage=private.usage()
        self.assertEqual(len(usage),1)
        enabled=transition_feedback(self.path,self.old,self.new)
        self.assertEqual(enabled["baseline"],1)
        self.assertEqual(enabled["cursor"],3)
        with self.assertRaises(Conflict):
            self.activation.require(self.consumer,self.old)
        self.activation.require(self.consumer,self.new)
        routed=configure(self.chat,self.new)
        await serve(self.consumer,routed,max_events=30)
        self.assertEqual(private.usage(),usage)
        disabled=transition_feedback(self.path,self.new,self.old)
        self.assertEqual(disabled["cursor"],enabled["cursor"])
        self.assertEqual(self.snapshot(),prior)
        with self.store.transaction(write=False) as db:
            self.assertEqual([r[0] for r in db.execute("SELECT mode FROM chat_activation_transitions ORDER BY seq")],["enable","disable"])

    async def test_reject_undrained_and_unresolved_chat(self):
        self.chat.send(self.room,self.human,"queued","queued",target=self.ai)
        for _ in range(2):
            before=self.snapshot()
            with self.assertRaises(Conflict):
                transition_feedback(self.path,self.old,self.new)
            self.assertEqual(self.snapshot(),before)
            if self.consumer.status()["delivery"] is None:
                self.consumer.claim()
        self.assertEqual(self.consumer.status()["delivery"]["status"],"leased")

    async def test_live_lease_and_worker_lock_refused(self):
        with self.store.transaction() as db:
            db.execute("CREATE TABLE chat_live(expires REAL)")
            db.execute("INSERT INTO chat_live VALUES(?)",(time.time()+60,))
        with self.assertRaises(Conflict):
            transition_feedback(self.path,self.old,self.new)
        with self.store.transaction() as db:
            db.execute("UPDATE chat_live SET expires=0")
        with activation_lock(self.path):
            with self.assertRaises(Conflict):
                transition_feedback(self.path,self.old,self.new)
        self.assertEqual(transition_feedback(self.path,self.old,self.new)["mode"],"enable")

    async def test_wrong_old_config_and_chat_binding_change_refused(self):
        changed=copy.deepcopy(self.new)
        changed["bindings"][self.ai]="two"
        with self.assertRaises(Conflict):
            transition_feedback(self.path,self.old,changed)
        wrong=copy.deepcopy(self.old)
        wrong["providers"]["two"]={"kind":"mock","unexpected":True}
        wrong_new={**wrong,"feedback":self.new["feedback"]}
        with self.assertRaises(Conflict):
            transition_feedback(self.path,wrong,wrong_new)
        self.activation.require(self.consumer,self.old)

    async def test_feedback_target_validation_and_reactivation_fence(self):
        for target in (self.evidence["id"],"f"*32):
            bad=copy.deepcopy(self.new)
            bad["feedback"]["targets"]=[target]
            with self.assertRaises(Conflict):
                transition_feedback(self.path,self.old,bad)
        transition_feedback(self.path,self.old,self.new)
        router=configure(self.chat,self.new)
        seq=router.feedback.schedule({"principal":"a","goal":"fixture","target":self.state["id"],"reads":[],"request_key":"a"*32})
        disabled=transition_feedback(self.path,self.new,self.old)
        self.assertEqual(disabled["unresolved_feedback"],1)
        self.assertEqual(router.feedback.status(seq)["delivery"],"queued")
        with self.assertRaises(Conflict):
            transition_feedback(self.path,self.old,self.new)
        self.activation.require(self.consumer,self.old)
        self.assertEqual(router.feedback.experiment.store.usage(),[])

    async def test_cli_fails_without_explicit_offline_ack_and_succeeds_with_it(self):
        oldpath=self.root/"old.json"; newpath=self.root/"new.json"
        oldpath.write_text(json.dumps(self.old));newpath.write_text(json.dumps(self.new))
        cmd=[sys.executable,"-B","-m","synora.activation_migration","--db",str(self.path),"--old-config",str(oldpath),"--new-config",str(newpath)]
        denied=subprocess.run(cmd,capture_output=True,text=True,timeout=15)
        self.assertNotEqual(denied.returncode,0)
        self.activation.require(self.consumer,self.old)
        result=subprocess.run(cmd+["--services-stopped"],capture_output=True,text=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)["mode"],"enable")
        self.activation.require(self.consumer,self.new)
