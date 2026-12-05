import io
import json
import tempfile
import unittest
import uuid
import time
import subprocess
import sys
from synora.store import Conflict
from rebuild.chat import Chat, make_app
from synora.runtime import Reply

class Capture:
    name, model = "mock", "test"
    def __init__(self):
        self.requests=[]
    async def complete(self, messages):
        self.requests.append(messages)
        return Reply("收到："+messages[-1]["content"],{})

class ChatTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.provider=Capture()
        self.chat=Chat(self.tmp.name,[self.provider])

    def test_multiturn_and_reopen(self):
        sid=self.chat.create("owner")
        first=uuid.uuid4().hex
        self.assertEqual(self.chat.send("owner",sid,first,"mock","第一句")["state"],"done")
        self.chat.send("owner",sid,first,"mock","第一句")
        self.assertEqual(len(self.provider.requests),1)
        self.chat.send("owner",sid,uuid.uuid4().hex,"mock","第二句")
        self.assertEqual([m["role"] for m in self.provider.requests[1]],["user","assistant","user"])
        self.assertEqual(len(Chat(self.tmp.name,[self.provider]).history("owner",sid)),2)
        self.assertEqual(self.chat.sessions("other"),[])
        with self.assertRaises(KeyError):
            self.chat.history("other",sid)

    def pending(self, sid, *, ledger=None):
        rid=uuid.uuid4().hex
        with self.chat.store.transaction() as db:
            event=self.chat.store._event(db,"rebuild.chat.requested",{"session":sid,"turn":rid},"owner")
            db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,NULL,'pending',?)",
                (rid,sid,event,"mock","interrupted",time.time()))
        if ledger is not None:
            ticket,_=self.chat.runtime.calls.begin(event,self.provider,"rebuild-chat",[{"role":"user","content":"interrupted"}])
            if ledger=="done":
                self.chat.runtime.calls.finish(event,self.provider,"rebuild-chat",ticket,reply=Reply("saved reply",{}))
        return rid,event

    def test_recover_saved_receipt_without_model_call(self):
        sid=self.chat.create("owner")
        rid,event=self.pending(sid,ledger="done")
        reopened=Chat(self.tmp.name,[self.provider])
        row=reopened.history("owner",sid)[0]
        self.assertEqual((row["state"],row["answer"]),("done","saved reply"))
        self.assertEqual(reopened.send("owner",sid,rid,"mock","interrupted")["answer"],"saved reply")
        self.assertEqual(self.provider.requests,[])
        reopened.send("owner",sid,uuid.uuid4().hex,"mock","next")
        self.assertEqual(self.provider.requests[0][1]["content"],"saved reply")

    def test_live_turn_not_recovered_then_interrupted_turn_can_continue(self):
        sid=self.chat.create("owner")
        rid,event=self.pending(sid,ledger="pending")
        reopened=Chat(self.tmp.name,[self.provider])
        with self.chat._session_lock(sid):
            self.assertEqual(reopened.history("owner",sid)[0]["state"],"pending")
            with self.assertRaises(Conflict):
                reopened.send("owner",sid,uuid.uuid4().hex,"mock","next")
            with self.assertRaises(KeyError):
                reopened.history("other",sid)
        self.assertEqual(reopened.history("owner",sid)[0]["state"],"uncertain")
        self.assertEqual(reopened.runtime.calls.status(event,"mock","rebuild-chat")["status"],"uncertain")
        self.assertEqual(reopened.send("owner",sid,rid,"mock","interrupted")["state"],"uncertain")
        self.assertEqual(self.provider.requests,[])
        self.assertEqual(reopened.send("owner",sid,uuid.uuid4().hex,"mock","next")["state"],"done")
        self.assertEqual(len(self.provider.requests),1)

    def test_interrupted_before_ledger_creation(self):
        sid=self.chat.create("owner")
        rid,event=self.pending(sid)
        self.assertEqual(self.chat.send("owner",sid,uuid.uuid4().hex,"mock","next")["state"],"done")
        self.assertEqual(self.chat.history("owner",sid)[0]["state"],"uncertain")
        self.assertIsNone(self.chat.runtime.calls.status(event,"mock","rebuild-chat"))
        self.assertEqual(len(self.provider.requests),1)

    def test_process_exit_releases_native_session_lock(self):
        sid=self.chat.create("owner")
        self.pending(sid,ledger="pending")
        path=str(self.chat.lock_dir / (sid+".lock"))
        subprocess.run([sys.executable,"-c",
            "import os,sys; from filelock import FileLock; lock=FileLock(sys.argv[1]); lock.acquire(); os._exit(0)",
            path],check=True,timeout=10)
        self.assertEqual(self.chat.history("owner",sid)[0]["state"],"uncertain")
        self.assertEqual(self.provider.requests,[])

    def test_wsgi_boundary(self):
        app=make_app(self.chat,lambda env: env.get("verified_test_identity"),"https://example.test")
        def call(path,owner=None,method="GET",body=None,origin=None):
            data=json.dumps(body).encode() if body is not None else b""
            env={"PATH_INFO":path,"REQUEST_METHOD":method,"CONTENT_LENGTH":str(len(data)),
                "CONTENT_TYPE":"application/json","wsgi.input":io.BytesIO(data),
                "verified_test_identity":owner,"HTTP_ORIGIN":origin}
            status=[]
            result=b"".join(app(env,lambda s,h:status.append(s)))
            return status[0],result
        self.assertTrue(call("/")[0].startswith("401"))
        self.assertTrue(call("/","owner")[0].startswith("200"))
        self.assertTrue(call("/api/sessions","owner","POST",{},None)[0].startswith("403"))
        status,data=call("/api/sessions","owner","POST",{},"https://example.test")
        self.assertTrue(status.startswith("201"))
        sid=json.loads(data)["id"]
        self.assertTrue(call("/api/history/"+sid,"other")[0].startswith("404"))

if __name__=="__main__":
    unittest.main()
