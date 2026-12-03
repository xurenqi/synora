import asyncio
import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from synora.chat import Chat
from synora.chat_choices import ChatChoices
from synora.chat_observation import ChatObservationQueue
from synora.chat_worker import configure, serve
from synora.chat_web import make_handler
from synora.cognition import CognitiveSpaces
from synora.events import EventConsumer
from synora.feedback import FeedbackWorker
from synora.runtime import Reply
from synora.store import Conflict, Store

class Provider:
    model="fixture"
    max_tokens=128
    def __init__(self,name):
        self.name=name
        self.requests=[]
        self.on_chat=None
        self.on_feedback=None
        self.remember=False
        self.raw_decision=None
    async def complete(self,messages):
        self.requests.append(messages)
        if messages[0]["content"].startswith("This is an explicit shared-state experiment"):
            if self.on_feedback:self.on_feedback()
            data=json.loads(messages[-1]["content"])
            return Reply(json.dumps({"body":data["blocks"][1]["body"],"attrs":{}}),{})
        if self.on_chat:self.on_chat()
        from synora.chat_autonomy import DECISION_PROMPT_V2
        if any(m["content"]==DECISION_PROMPT_V2 for m in messages):
            return Reply(self.raw_decision if self.raw_decision is not None else "chat reply\nSYNORA_REMEMBER="+("YES" if self.remember else "NO"),{})
        return Reply("chat reply",{})

class ChoiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.chat=Chat(Store(self.root/"chat.db"))
        self.human=self.chat.member("Human")
        self.other=self.chat.member("Other")
        self.ai=self.chat.member("AI","ai")
        self.room=self.chat.room("private",[self.human,self.ai])
        self.other_room=self.chat.room("other",[self.human,self.other,self.ai])
        self.spaces=CognitiveSpaces(self.chat,self.root/"private");self.spaces.provision(self.ai)
        self.cap=self.spaces.bind(self.ai,"operator",writable=True)
        self.state=self.cap.create("state","",{})
        self.a,self.b=Provider("a"),Provider("b")
        self.config={"providers":{"a":{"kind":"mock"},"b":{"kind":"mock"}},
            "bindings":{self.ai:"a"},"cognition":{"root":str(self.root/"private"),"rooms":{}},
            "feedback":{"identity":self.ai,"principals":{"a":"a","b":"b"},"targets":[self.state["id"]],"reads":[]}}
        self.policy={"after_chat_event":0,"room":self.room,"human":self.human,"target":self.state["id"],
            "principals":["a","b"],"max_input_bytes":8192,"max_output_tokens":128,
            "ttl_seconds":3600,"max_pending":4,"max_message_bytes":2048}
        self.reopen()
        self.counter=0

    def reopen(self):
        with patch("synora.chat_worker.MockProvider",side_effect=[self.a,self.b]):
            self.router=configure(self.chat,self.config)
        self.choices=ChatChoices(self.chat,self.policy,self.ai)
        self.queue=ChatObservationQueue(self.chat,self.router.feedback,self.policy,choices=self.choices)
        self.router.chat_observations=self.queue
        self.router.private.context_reader=self.queue.chat_context
        self.consumer=EventConsumer(self.chat.store,"test-cognition-chat")

    def message(self,body,*,room=None,human=None,use=False,request=None):
        self.counter+=1
        r=room or self.room;h=human or self.human
        consent=(lambda db,seq,replay:self.choices.record_context(db,r,h,self.ai,seq,replay)) if use else None
        return self.chat.send(r,h,body,request or str(self.counter),target=self.ai,context_choice=consent)

    def event(self,msg):
        return next(e for e in self.chat.store.events() if e["topic"]=="chat.message" and e["payload"]["message_seq"]==msg["seq"])

    async def process(self):
        await serve(self.consumer,self.router,max_events=100)

    def context_messages(self):
        return [m for req in self.a.requests+self.b.requests for m in req
                if m["role"]=="system" and m["content"].startswith("User-selected current cognitive state")]

    async def test_selection_to_feedback_and_opted_in_chat(self):
        first=self.message("I like tea")
        self.assertEqual(self.choices.select(self.room,self.human,first["seq"]),{"status":"selected"})
        self.assertEqual(self.choices.select(self.room,self.human,first["seq"]),{"status":"selected"})
        self.reopen()
        await self.process()
        self.assertEqual(self.cap.get(self.state["id"])["revision"],2)
        self.assertIn("I like tea",self.cap.get(self.state["id"])["body"])
        self.assertEqual(self.context_messages(),[])
        self.message("ordinary question");await self.process()
        self.assertEqual(self.context_messages(),[])
        self.message("opted-in question",use=True);await self.process()
        self.assertEqual(len(self.context_messages()),1)
        self.assertIn("I like tea",self.context_messages()[0]["content"])
        second=self.message("I prefer coffee")
        self.choices.select(self.room,self.human,second["seq"]);await self.process()
        self.message("read latest",use=True);await self.process()
        self.assertIn("I prefer coffee",self.context_messages()[-1]["content"])
        self.assertEqual(self.cap.get(self.state["id"])["revision"],3)
        self.assertEqual(len(self.cap.list(kind="evidence.observation")),2)
        self.assertEqual(self.chat.store.usage(),[])

    async def test_revoke_before_capture_and_after_apply(self):
        m=self.message("cancelled before capture")
        self.choices.select(self.room,self.human,m["seq"])
        self.choices.select(self.room,self.human,m["seq"],revoke=True)
        await self.process()
        self.assertEqual(self.cap.get(self.state["id"])["revision"],1)
        self.assertEqual(self.cap.list(kind="evidence.observation"),[])
        m=self.message("then revoked")
        self.choices.select(self.room,self.human,m["seq"]);await self.process()
        self.assertEqual(self.cap.get(self.state["id"])["revision"],2)
        self.choices.select(self.room,self.human,m["seq"],revoke=True)
        self.message("opt-in after revoke",use=True);await self.process()
        self.assertEqual(self.context_messages(),[])
        next_m=self.message("new statement")
        self.choices.select(self.room,self.human,next_m["seq"]);await self.process()
        self.assertEqual(self.cap.get(self.state["id"])["revision"],2)
        self.assertEqual(self.choices.select(self.room,self.human,m["seq"]),{"status":"revoked"})

    async def test_scope_and_idempotent_send(self):
        m=self.message("outside",room=self.other_room)
        with self.assertRaises(PermissionError):self.choices.select(self.other_room,self.human,m["seq"])
        with self.assertRaises(PermissionError):self.message("outside",room=self.other_room,use=True)
        m=self.message("private",use=True,request="same")
        self.assertEqual(self.message("private",use=True,request="same"),m)
        with self.assertRaises(Conflict):self.message("private",request="same")
        with self.assertRaises(PermissionError):self.choices.select(self.room,self.other,m["seq"])
        self.chat.add_member(self.room,self.other)
        with self.assertRaises(PermissionError):self.choices.select(self.room,self.human,m["seq"])
        with self.assertRaises(PermissionError):self.message("group now",use=True)

    async def test_revoke_after_admission_no_model_call(self):
        m=self.message("before call")
        self.choices.select(self.room,self.human,m["seq"])
        self.queue.capture_selected()
        receipt=self.queue.drain_one()
        self.choices.select(self.room,self.human,m["seq"],revoke=True)
        for _ in range(30):
            if await self.router.feedback.poll() is None:break
        self.assertEqual(self.router.feedback.status(receipt["feedback_event"])["receipt"]["status"],"outside_scope_before_call")
        self.assertEqual(self.a.requests+self.b.requests,[])

    async def test_publication_fence_when_audience_changes(self):
        m=self.message("state source");self.choices.select(self.room,self.human,m["seq"]);await self.process()
        m=self.message("read state",use=True)
        self.a.on_chat=lambda:self.chat.add_member(self.room,self.other)
        self.assertEqual(await self.router.handle(self.event(m)),{"skipped":"cognitive context revoked"})
        history=self.chat.history(self.room,self.human)
        self.assertFalse(any(x["reply_to"]==m["seq"] for x in history))

    async def test_manual_state_update_not_injected(self):
        self.cap.update(self.state["id"],1,body="unrelated secret")
        self.message("read",use=True);await self.process()
        self.assertEqual(self.context_messages(),[])
        self.assertFalse(any("unrelated secret" in m["content"] for req in self.a.requests for m in req))

    async def test_http_choice_requires_authenticated_owner_and_origin(self):
        outer=self
        class Access:
            def authenticate(self,headers):
                caller=headers.get("X-Fixture-User")
                if caller not in (outer.human,outer.other):raise PermissionError()
                return {"id":caller,"name":"fixture","kind":"human"}
        class Live:
            def admit(self,db,target):pass
        self.attach_autonomy()
        server=ThreadingHTTPServer(("127.0.0.1",0),make_handler(self.chat,8767,"https://fixture.invalid",
            access=Access(),live=Live(),choices=self.choices))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        def request(path,body,caller,origin="https://fixture.invalid"):
            c=HTTPConnection("127.0.0.1",server.server_address[1],timeout=5)
            headers={"Host":"fixture.invalid","Origin":origin,"Content-Type":"application/json"}
            if caller:headers["X-Fixture-User"]=caller
            c.request("POST",path,json.dumps(body),headers)
            r=c.getresponse();data=json.loads(r.read());c.close();return r.status,data
        def get_status(room,caller):
            c=HTTPConnection("127.0.0.1",server.server_address[1],timeout=5)
            headers={"Host":"fixture.invalid"}
            if caller:headers["X-Fixture-User"]=caller
            c.request("GET","/api/cognition/status?room="+room,headers=headers)
            r=c.getresponse();data=json.loads(r.read());c.close();return r.status,data
        try:
            m=self.message("selected by browser")
            body={"room":self.room,"message_seq":m["seq"],"revoke":False}
            self.assertEqual(request("/api/cognition/choice",body,None)[0],401)
            self.assertEqual(request("/api/cognition/choice",body,self.other)[0],403)
            self.assertEqual(request("/api/cognition/choice",body,self.human,"https://other.invalid")[0],403)
            self.assertEqual(request("/api/cognition/choice",body,self.human),(200,{"status":"selected"}))
            self.assertEqual(get_status(self.room,None)[0],401)
            self.assertEqual(get_status(self.room,self.other)[0],403)
            self.assertEqual(get_status(self.other_room,self.human)[0],403)
            self.assertEqual(get_status(self.room,self.human),(200,[{"message_seq":m["seq"],"decision":None,"stage":"selected"}]))
            payload={"room":self.room,"body":"use state","request":"http-opt-in","target":self.ai,"use_cognition":True}
            status,out=request("/api/messages",payload,self.human)
            self.assertEqual(status,200,out)
            self.assertTrue(self.choices.context_allowed(self.room,self.human,self.ai,out["seq"]))
            self.assertEqual(request("/api/messages",{**payload,"use_cognition":False},self.human)[0],409)
            grant={"room":self.room,"enabled":True}
            self.assertEqual(request("/api/cognition/autonomy",grant,None)[0],401)
            self.assertEqual(request("/api/cognition/autonomy",grant,self.other)[0],403)
            self.assertEqual(request("/api/cognition/autonomy",grant,self.human,"https://other.invalid")[0],403)
            status,result=request("/api/cognition/autonomy",grant,self.human)
            self.assertEqual(status,200)
            self.assertTrue(result["enabled"])
            status,result=request("/api/cognition/autonomy",{**grant,"enabled":False},self.human)
            self.assertEqual(status,200)
            self.assertFalse(result["enabled"])
        finally:
            server.shutdown();server.server_close();thread.join(timeout=2)

    async def test_reset_rebuilds_only_from_fresh_selected_events(self):
        m=self.message("old secret")
        self.choices.select(self.room,self.human,m["seq"]);await self.process()
        self.choices.select(self.room,self.human,m["seq"],revoke=True)
        old=self.message("unprocessed before reset")
        self.choices.select(self.room,self.human,old["seq"]);self.queue.capture_selected()
        before=self.router.feedback.experiment.store.usage()
        receipt=self.queue.reset("a"*32)
        self.assertEqual(receipt["revision"],3)
        self.assertEqual(self.cap.get(self.state["id"])["body"],"")
        self.assertEqual(self.router.feedback.experiment.store.usage(),before)
        self.assertEqual(len(self.cap.list(kind="evidence.observation")),2)
        self.reopen()
        self.assertEqual(self.queue.reset("a"*32),receipt)
        self.assertEqual(self.queue.capture(self.event(old)["seq"])["status"],"revoked")
        fresh=self.message("new authorized fact")
        self.choices.select(self.room,self.human,fresh["seq"]);await self.process()
        self.assertEqual(self.cap.get(self.state["id"])["revision"],4)
        self.message("read clean state",use=True);await self.process()
        self.assertIn("new authorized fact",self.context_messages()[-1]["content"])
        self.assertNotIn("old secret",self.context_messages()[-1]["content"])
        self.assertEqual(len(self.cap.history(self.state["id"])),4)
        self.assertEqual(self.queue.reset("a"*32),receipt)
        self.assertEqual(self.cap.get(self.state["id"])["revision"],4)

    async def test_reset_refuses_unfinished_feedback(self):
        m=self.message("pending")
        self.choices.select(self.room,self.human,m["seq"])
        self.queue.capture_selected()
        self.queue.drain_one()
        with self.assertRaises(Conflict):self.queue.reset("a"*32)
        self.assertEqual(self.cap.get(self.state["id"])["revision"],1)
        self.assertEqual(self.router.feedback.experiment.store.usage(),[])

    async def test_revocation_during_feedback_discards_proposal(self):
        m=self.message("selected then revoked")
        self.choices.select(self.room,self.human,m["seq"]);self.queue.capture_selected()
        receipt=self.queue.drain_one()
        self.a.on_feedback=lambda:self.choices.select(self.room,self.human,m["seq"],revoke=True)
        for _ in range(30):
            if await self.router.feedback.poll() is None:break
        result=self.router.feedback.status(receipt["feedback_event"])
        self.assertEqual(result["receipt"],{"status":"outside_scope_after_call"})
        self.assertEqual(result["delivery"],"done")
        self.assertEqual(self.cap.get(self.state["id"])["revision"],1)
        self.assertEqual(len(self.a.requests),1)

    async def test_revocation_during_chat_does_not_publish_or_resend(self):
        source=self.message("state source")
        self.choices.select(self.room,self.human,source["seq"]);await self.process()
        m=self.message("read state",use=True)
        self.a.on_chat=lambda:self.choices.select(self.room,self.human,source["seq"],revoke=True)
        e=self.event(m)
        self.assertEqual(await self.router.handle(e),{"skipped":"cognitive context revoked"})
        calls=len(self.a.requests)
        self.assertEqual(await self.router.handle(e),{"skipped":"cognitive context revoked"})
        self.assertEqual(len(self.a.requests),calls)
        self.assertFalse(any(x["reply_to"]==m["seq"] for x in self.chat.history(self.room,self.human)))

    async def test_reset_cli_requires_exclusive_lock_and_existing_activation(self):
        import subprocess,sys
        from synora.activation_migration import activation_lock
        from synora.chat_activation import Activation,CONSUMER
        config=self.root/"config.json";config.write_text(json.dumps(self.config))
        policy=self.root/"policy.json"
        # CLI uses bounded shared adapters, but admission/reset does not connect.
        cfg={**self.config,"providers":{n:{"kind":"shared","model":n,
             "socket":str(self.root/n/"provider.sock"),"max_tokens":128} for n in ("a","b")}}
        config.write_text(json.dumps(cfg))
        policy.write_text(json.dumps(self.policy))
        Activation(self.chat.store).initialize(EventConsumer(self.chat.store,CONSUMER),cfg)
        # Protected shared policy cannot be installed by the unprivileged test.
        # The lock must deny reset before configuration or network is touched.
        base=[sys.executable,"-B","-m","synora.chat_worker","--db",str(self.chat.store.path),
              "--config",str(config),"--allow-network","--live-grant",str(self.root/"absent"),
              "--chat-observation-policy",str(policy),"--reset-chat-cognition","a"*32]
        with activation_lock(self.chat.store.path):
            r=subprocess.run(base,capture_output=True,text=True,timeout=10)
        self.assertNotEqual(r.returncode,0)
        self.assertIn("activation transition or worker is active",r.stderr)
        self.assertEqual(self.cap.get(self.state["id"])["revision"],1)

    def attach_autonomy(self):
        from synora.chat_autonomy import Autonomy
        self.router.autonomy=Autonomy(self.choices)
        self.choices.autonomy=self.router.autonomy
        self.router.private.autonomy=self.router.autonomy
        return self.router.autonomy

    async def test_autonomy_default_off_fresh_scope_and_no_extra_selection_call(self):
        a=self.attach_autonomy()
        self.assertFalse(a.status(self.room,self.human)["enabled"])
        old=self.message("old message")
        a.set_enabled(self.room,self.human,True)
        self.a.remember=True
        await self.process()
        self.assertEqual(len(self.a.requests),1)
        self.assertEqual(self.cap.get(self.state["id"])["revision"],1)
        m=self.message("new durable preference")
        await self.process()
        self.assertEqual(len(self.a.requests),3) # old reply, new reply, one feedback
        self.assertEqual(self.cap.get(self.state["id"])["revision"],2)
        self.assertIn("new durable preference",self.cap.get(self.state["id"])["body"])
        self.assertEqual(self.chat.history(self.room,self.human)[-1]["body"],"chat reply")
        self.a.remember=False
        self.reopen();a=self.attach_autonomy()
        self.assertTrue(a.status(self.room,self.human)["enabled"])
        self.message("hello");await self.process()
        self.assertEqual(len(self.a.requests),4)
        self.assertEqual(len(self.context_messages()),1)
        self.assertIn("new durable preference",self.context_messages()[0]["content"])
        self.assertEqual(self.cap.get(self.state["id"])["revision"],2)
        before=len(self.a.requests)+len(self.b.requests)
        await self.process()
        self.assertEqual(len(self.a.requests)+len(self.b.requests),before)
        self.assertEqual((await self.router.handle(self.event(m)))["reply_seq"],m["seq"]+1)

    async def test_autonomy_second_feedback_provider_and_manual_mode_after_pause(self):
        a=self.attach_autonomy()
        a.set_enabled(self.room,self.human,True)
        self.a.remember=True
        self.message("one");await self.process()
        self.message("two");await self.process()
        self.assertEqual(self.cap.get(self.state["id"])["revision"],3)
        self.assertEqual(len(self.b.requests),1)
        a.set_enabled(self.room,self.human,False)
        self.message("ordinary");await self.process()
        self.assertEqual(self.cap.get(self.state["id"])["revision"],3)
        count=len(self.context_messages())
        self.message("manual read",use=True);await self.process()
        self.assertEqual(len(self.context_messages()),count+1)
        self.assertIn("two",self.context_messages()[-1]["content"])

    async def test_autonomy_disable_pending_and_no_replay_after_reenable(self):
        a=self.attach_autonomy();a.set_enabled(self.room,self.human,True)
        self.a.remember=True
        m=self.message("pending")
        await self.router.handle(self.event(m))
        self.queue.capture_selected();receipt=self.queue.drain_one()
        self.assertEqual(receipt["status"],"admitted")
        a.set_enabled(self.room,self.human,False)
        a.set_enabled(self.room,self.human,True)
        await self.process()
        self.assertEqual(self.cap.get(self.state["id"])["revision"],1)
        self.assertEqual(len(self.a.requests),1)
        self.assertEqual(self.router.feedback.status(receipt["feedback_event"])["receipt"]["status"],"outside_scope_before_call")

    async def test_autonomy_revocation_during_reply_and_predecision_refusal(self):
        a=self.attach_autonomy();a.set_enabled(self.room,self.human,True)
        self.a.remember=True
        m=self.message("cancelled")
        self.a.on_chat=lambda:a.set_enabled(self.room,self.human,False)
        e=self.event(m)
        self.assertEqual(await self.router.handle(e),{"skipped":"cognitive context revoked"})
        self.assertEqual(await self.router.handle(e),{"skipped":"cognitive context revoked"})
        self.assertEqual(len(self.a.requests),1)
        self.a.on_chat=None
        a.set_enabled(self.room,self.human,True)
        n=self.message("do not store")
        self.assertEqual(self.choices.select(self.room,self.human,n["seq"],revoke=True),{"status":"revoked"})
        await self.process()
        self.assertEqual(self.cap.get(self.state["id"])["revision"],1)

    async def test_autonomy_invalid_decision_and_other_room(self):
        a=self.attach_autonomy()
        with self.assertRaises(PermissionError):a.set_enabled(self.other_room,self.human,True)
        with self.assertRaises(PermissionError):a.set_enabled(self.room,self.other,True)
        a.set_enabled(self.room,self.human,True)
        self.a.remember=True
        self.message("other",room=self.other_room);await self.process()
        self.a.raw_decision='{"reply":"x","remember":true,"remember":true}'
        self.message("invalid");await self.process()
        self.assertEqual(self.cap.get(self.state["id"])["revision"],1)
        self.assertEqual(self.chat.history(self.room,self.human)[-1]["body"],"这次模型没有返回可用的回复。")
        self.assertEqual(len(self.a.requests),2)


    async def test_autonomy_plain_text_fallback_does_not_select_source(self):
        from synora.chat_autonomy import DECISION_PROMPT_V2, parse_decision
        a=self.attach_autonomy();a.set_enabled(self.room,self.human,True)
        self.a.raw_decision="中午好呀！我不需要吃饭，你吃了吗？"
        self.message("中午好");await self.process()
        self.assertEqual(self.chat.history(self.room,self.human)[-1]["body"],self.a.raw_decision)
        self.assertEqual(len(self.a.requests),1)
        self.assertEqual(self.cap.get(self.state["id"])["revision"],1)
        system=[m["content"] for m in self.a.requests[0] if m["role"]=="system"]
        self.assertIn(DECISION_PROMPT_V2,system)
        self.assertFalse(any("Return only your message body" in x for x in system))
        self.assertEqual(parse_decision("valid\nSYNORA_REMEMBER=YES"),("valid",True))
        self.assertEqual(parse_decision("hello\nSYNORA_REMEMBER=NO"),("hello",False))
        self.assertEqual(parse_decision(" "*36),("这次模型没有返回可用的回复。",False))
        self.assertEqual(parse_decision("hello"),("hello",False))
        for bad_marker in ("SYNORA_REMEMBER=YES", "hello\nSYNORA_REMEMBER=YES\nSYNORA_REMEMBER=NO", "hello\nSYNORA_REMEMBER=yes", "hello\nSYNORA_REMEMBER=YES\nextra"):
            self.assertFalse(parse_decision(bad_marker)[1])
        for bad in ('{"reply":"x","remember":"true"}','{"reply":"x","remember":true,"remember":false}',
                    '{"reply":"x","remember":true','```json\n{"reply":"x","remember":true}\n```','["x",true]'):
            self.assertEqual(parse_decision(bad),("这次模型没有返回可用的回复。",False))
        a.set_enabled(self.room,self.human,False)
        self.message("ordinary");await self.process()
        self.assertTrue(any("Return only your message body" in m["content"] for m in self.a.requests[-1] if m["role"]=="system"))


    async def test_trailer_decisions_distinguish_missing_invalid_and_no(self):
        from synora.chat_autonomy import parse_prefix_decision
        a=self.attach_autonomy();a.set_enabled(self.room,self.human,True)
        cases=[
            ("这条我记下了。","missing"),
            ("你好呀！\nSYNORA_REMEMBER=NO","no"),
            ("SYNORA_REMEMBER=YES\nreply\nSYNORA_REMEMBER=NO","invalid"),
            ("SYNORA_REMEMBER=YES\nreply","invalid"),
            ("SYNORA_REMEMBER=YES","invalid"),
            (" "*36,"missing"),
            ("独立练习偏好。\nSYNORA_REMEMBER=YES","yes"),
        ]
        for raw,detail in cases:
            self.a.raw_decision=raw
            m=self.message("new preference "+detail);await self.process()
            status=next(x for x in self.choices.statuses(self.room,self.human) if x["message_seq"]==m["seq"])
            self.assertEqual(status["decision"],detail)
            self.assertEqual(status["stage"],"applied" if detail=="yes" else None)
        self.assertEqual(len(self.a.requests),8)
        self.assertEqual(self.cap.get(self.state["id"])["revision"],2)
        self.assertEqual(parse_prefix_decision("SYNORA_REMEMBER=NO\n```cpp\nint x = 0;\n```"),("```cpp\nint x = 0;\n```","no"))
        with self.assertRaises(PermissionError):self.choices.statuses(self.room,self.other)
        with self.assertRaises(PermissionError):self.choices.statuses(self.other_room,self.human)
        self.reopen();self.attach_autonomy()
        self.assertEqual(self.choices.statuses(self.room,self.human)[0]["stage"],"applied")
        self.choices.select(self.room,self.human,m["seq"],revoke=True)
        self.assertEqual(self.choices.statuses(self.room,self.human)[0]["stage"],"revoked")

    async def test_outcome_only_after_private_terminal_receipt_and_restart(self):
        a=self.attach_autonomy();a.set_enabled(self.room,self.human,True)
        self.a.remember=True
        m=self.message("authorized test")
        await self.router.handle(self.event(m))
        self.assertEqual(self.choices.statuses(self.room,self.human)[0]["stage"],"selected")
        self.queue.capture_selected();self.queue.drain_one()
        self.assertEqual(self.queue.publish_outcomes(),0)
        self.assertEqual(self.choices.statuses(self.room,self.human)[0]["stage"],"captured")
        for _ in range(30):
            if await self.router.feedback.poll() is None:break
        # Simulate interruption before projection, then reconcile without calls.
        self.reopen();self.attach_autonomy()
        before=len(self.a.requests)+len(self.b.requests)
        self.assertEqual(self.choices.statuses(self.room,self.human)[0]["stage"],"captured")
        self.assertEqual(self.queue.publish_outcomes(),1)
        self.assertEqual(self.queue.publish_outcomes(),0)
        self.assertEqual(self.choices.statuses(self.room,self.human)[0]["stage"],"applied")
        self.assertEqual(len(self.a.requests)+len(self.b.requests),before)


    async def test_observability_preserves_cached_trailer_transport(self):
        import synora.chat_autonomy as module
        from synora.chat_autonomy import DECISION_PROMPT_V2
        a=self.attach_autonomy();a.set_enabled(self.room,self.human,True)
        m=self.message("legacy fixture");e=self.event(m)
        with self.chat.store.transaction() as db:
            self.assertTrue(a.plan(db,e["seq"],m,new_route=True))
        msgs=[{"role":"user","content":"Human: legacy fixture"}]
        self.a.raw_decision="old reply\nSYNORA_REMEMBER=YES"
        with patch.object(module,"DECISION_PROMPT",DECISION_PROMPT_V2):
            await self.router.private.respond(self.ai,self.room,m["seq"],e["seq"],"AI",
                msgs,requester=self.human,autonomous=True)
        before=len(self.a.requests)
        result=await self.router.private.respond(self.ai,self.room,m["seq"],e["seq"],"AI",
                msgs,requester=self.human,autonomous=True)
        self.assertEqual((result.text,result.remember,result.decision_detail),("old reply",True,"yes"))
        self.assertEqual(len(self.a.requests),before)


    async def test_projection_no_change_and_invalid_proposal_do_not_claim_write(self):
        a=self.attach_autonomy();a.set_enabled(self.room,self.human,True)
        self.a.remember=True
        original=self.a.complete
        async def no_change(messages):
            if messages[0]["content"].startswith("This is an explicit shared-state experiment"):
                self.a.requests.append(messages)
                return Reply('{"no_change":true}',{})
            return await original(messages)
        self.a.complete=no_change
        m=self.message("duplicate information");await self.process()
        self.assertEqual(self.choices.statuses(self.room,self.human)[0]["stage"],"no_change")
        async def invalid(messages):
            self.b.requests.append(messages)
            return Reply('{"body":"x","attrs":{},"revision":2}',{})
        self.b.complete=invalid
        n=self.message("another observation");await self.process()
        self.assertEqual(self.choices.statuses(self.room,self.human)[0],{"message_seq":n["seq"],"decision":"yes","stage":"rejected"})
        self.assertEqual(self.cap.get(self.state["id"])["revision"],1)
