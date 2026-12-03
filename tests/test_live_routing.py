import asyncio
import json
import socket
import tempfile
import time
import unittest
from pathlib import Path
from threading import Thread
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from synora.chat import Chat
from synora.store import Store, Conflict
from synora.runtime import Runtime, Reply
from synora.cognition import CognitiveSpaces
from synora.private_chat import PrivateChat
from synora.chat_router import ChatRouter
from synora.chat_live import LiveChat, AIUnavailable
from synora.chat_activation import Activation, CONSUMER
from synora.chat_worker import configure, serve
from synora.events import EventConsumer
from synora.chat_web import make_handler
from synora.shared_model_gateway import start, probe

class Fake:
    name="fake"
    model="synthetic"
    def __init__(self):self.calls=[]
    async def complete(self,messages):
        self.calls.append(messages)
        return Reply("synthetic reply",{})

class LiveRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.chat=Chat(Store(self.root/"chat.db"))
        self.human=self.chat.member("Human")
        self.a=self.chat.member("First AI","ai")
        self.b=self.chat.member("Second AI","ai")
        self.room=self.chat.room("Shared",[self.human,self.a,self.b])
        self.other=self.chat.room("Other",[self.human,self.a])
        self.spaces=CognitiveSpaces(self.chat,self.root/"private")
        for ai in (self.a,self.b):self.spaces.provision(ai)
        self.gwroot=self.root/"gateway";self.gwroot.mkdir(mode=0o700)
        self.config={"providers":{"shared":{"kind":"shared","socket":str(self.gwroot/"provider.sock"),"model":"synthetic","max_tokens":128}},
            "bindings":{self.a:"shared"},"cognition":{"root":str(self.root/"private"),"rooms":{}}}
        self.grant=self.root/"enabled"

    async def test_private_context_scoped_to_identity_and_room(self):
        cap=self.spaces.bind(self.a,"operator",writable=True)
        block=cap.create("note","APPROVED_FIRST_ROOM")
        cap.create("note","UNAPPROVED_FIRST_PRIVATE")
        second=self.spaces.bind(self.b,"operator",writable=True).create("note","APPROVED_SECOND_ROOM")
        bindings={self.a:"fake",self.b:"fake"}
        config={"root":str(self.root/"private"),"rooms":{self.a:{self.room:[{"id":block["id"],"revision":1}]},self.b:{self.room:[{"id":second["id"],"revision":1}]}}}
        fake=Fake()
        rt=Runtime(self.chat.store);rt.register_provider(fake)
        private=PrivateChat(self.chat,bindings,rt.providers,config)
        router=ChatRouter(self.chat,rt,bindings,private=private)
        async def ask(room,ai,key):
            self.chat.send(room,self.human,"question",key,target=ai)
            event=self.chat.store.events()[-1]
            return event,await router.handle(event)
        event,result=await ask(self.room,self.a,"first")
        await ask(self.room,self.b,"second")
        await ask(self.other,self.a,"third")
        self.assertIn("APPROVED_FIRST_ROOM",str(fake.calls[0]))
        self.assertNotIn("APPROVED_SECOND_ROOM",str(fake.calls[0]))
        self.assertNotIn("UNAPPROVED_FIRST_PRIVATE",str(fake.calls))
        self.assertIn("APPROVED_SECOND_ROOM",str(fake.calls[1]))
        self.assertNotIn("APPROVED_FIRST_ROOM",str(fake.calls[1:]))
        self.assertNotIn("APPROVED_SECOND_ROOM",str(fake.calls[2]))
        self.assertEqual(self.chat.store.usage(),[])
        self.assertEqual(len(private.runtimes[self.a].store.usage()),2)
        self.assertEqual(len(private.runtimes[self.b].store.usage()),1)
        reopened=PrivateChat(self.chat,bindings,rt.providers,config)
        self.assertEqual(await ChatRouter(self.chat,rt,bindings,private=reopened).handle(event),result)
        self.assertEqual(len(fake.calls),3)
        self.assertNotIn("APPROVED_FIRST_ROOM",str(self.chat.history(self.room,self.human)))
        cap.update(block["id"],1,body="CHANGED_UNAPPROVED")
        self.chat.send(self.room,self.human,"q","fourth",target=self.a)
        with self.assertRaises(Conflict):await router.handle(self.chat.store.events()[-1])
        self.assertEqual(len(fake.calls),3)
        invalid={"root":config["root"],"rooms":{self.a:{self.room:[{"id":second["id"],"revision":1}]}}}
        with self.assertRaises(KeyError):PrivateChat(self.chat,bindings,rt.providers,invalid)

    async def test_real_socket_live_worker_and_revocation(self):
        calls=[]
        def complete(payload):
            calls.append(payload)
            return {"choices":[{"finish_reason":"stop","message":{"content":"synthetic reply"}}],"usage":{"prompt_tokens":1}}
        with patch("synora.chat_live.grant_active",return_value=True) as grant,patch("synora.shared_model_gateway.grant_active",return_value=True):
            stop_gateway,thread=start(self.gwroot,"synthetic",complete,self.grant,peer=lambda *args:True)
            live=LiveChat(self.chat.store,self.config,self.grant)
            try:
                self.assertFalse(live.member_ready(self.a))
                consumer=EventConsumer(self.chat.store,CONSUMER)
                self.chat.send(self.room,self.human,"old","old",target=self.a)
                Activation(self.chat.store).initialize(consumer,self.config)
                router=configure(self.chat,self.config,allow_network=True,live=live)
                stop=asyncio.Event()
                task=asyncio.create_task(serve(consumer,router,follow=True,stop=stop,interval=.1,live=live))
                try:
                    for _ in range(50):
                        if live.member_ready(self.a):break
                        await asyncio.sleep(.1)
                    self.assertTrue(live.member_ready(self.a))
                    self.assertFalse(live.member_ready(self.b))
                    ask=self.chat.send(self.room,self.human,"new","new",target=self.a,admit=live.admit)
                    for _ in range(50):
                        if len(self.chat.history(self.room,self.human))==3:break
                        await asyncio.sleep(.1)
                    self.assertEqual(len(calls),1)
                    self.assertEqual(self.chat.history(self.room,self.human)[-1]["reply_to"],ask["seq"])
                    self.assertEqual(self.chat.store.usage(),[])
                    self.assertEqual(len(router.private.runtimes[self.a].store.usage()),1)
                    grant.return_value=False
                    self.assertFalse(live.member_ready(self.a))
                    with self.assertRaises(AIUnavailable):
                        self.chat.send(self.room,self.human,"denied","denied",target=self.a,admit=live.admit)
                    self.assertEqual(self.chat.send(self.room,self.human,"new","new",target=self.a,admit=live.admit),ask)
                finally:
                    stop.set();await asyncio.wait_for(task,5)
                self.assertFalse(live.member_ready(self.a))
            finally:
                stop_gateway.set();thread.join(3)
        self.assertEqual(len(calls),1)

    async def test_http_live_gate_and_room_visibility(self):
        live=LiveChat(self.chat.store,self.config,self.grant)
        class Access:
            def authenticate(inner,headers):
                if headers.get("X-Test")!="ok":raise PermissionError()
                return {"id":self.human,"kind":"human","name":"Human"}
        with ThreadingHTTPServer(("127.0.0.1",0),make_handler(self.chat,0,"https://example.invalid",access=Access(),live=live)) as server:
            t=Thread(target=server.serve_forever,daemon=True);t.start()
            def req(path,body=None,auth=True):
                c=HTTPConnection("127.0.0.1",server.server_address[1],timeout=3)
                headers={"Host":"example.invalid","Origin":"https://example.invalid","Content-Type":"application/json"}
                if auth:headers["X-Test"]="ok"
                try:
                    c.request("GET" if body is None else "POST",path,None if body is None else json.dumps(body),headers)
                    r=c.getresponse();return r.status,json.loads(r.read())
                finally:c.close()
            try:
                self.assertEqual(req("/api/members?room="+self.room,auth=False)[0],401)
                self.assertFalse(any(x["available"] for x in req("/api/members?room="+self.room)[1]))
                body={"room":self.room,"body":"test","request":"target","target":self.a}
                self.assertEqual(req("/api/messages",body),(409,{"error":"ai_unavailable"}))
                self.assertEqual(req("/api/messages",{**body,"request":"ordinary","target":None})[0],200)
                Activation(self.chat.store).initialize(EventConsumer(self.chat.store,CONSUMER),self.config)
                with patch("synora.chat_live.grant_active",return_value=True) as grant,patch.object(live,"_socket_ready",return_value=True):
                    live.pulse([self.a])
                    members=req("/api/members?room="+self.room)[1]
                    self.assertEqual({x["id"] for x in members if x["available"]},{self.a})
                    self.assertEqual(req("/api/messages",body)[0],200)
                    self.assertEqual(req("/api/messages",{**body,"request":"other","target":self.b})[0],409)
                    with self.chat.store.transaction() as db:db.execute("UPDATE chat_live SET expires=?",(time.time()-1,))
                    self.assertEqual(req("/api/messages",{**body,"request":"expired"})[0],409)
                    self.assertEqual(req("/api/messages",body)[0],200)
            finally:server.shutdown();t.join(3)

    async def test_stale_socket_recovery_and_no_inference_probe(self):
        path=self.gwroot/"provider.sock"
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as old:
            old.bind(str(path));path.chmod(0o600)
        calls=[]
        with patch("synora.shared_model_gateway.grant_active",return_value=True):
            stop,t=start(self.gwroot,"synthetic",lambda p:calls.append(p),self.grant,peer=lambda *args:True)
            try:
                self.assertTrue(probe(path,"synthetic"))
                self.assertFalse(probe(path,"other-model"))
                with self.assertRaises(OSError):start(self.gwroot,"synthetic",lambda p:None,self.grant)
                self.assertTrue(probe(path,"synthetic"))
            finally:stop.set();t.join(3)
        self.assertEqual(calls,[])


    async def test_autonomy_text_decision_real_shared_socket(self):
        from synora.chat_choices import ChatChoices
        from synora.chat_autonomy import Autonomy, DECISION_PROMPT_V2
        calls=[]
        def complete(payload):
            calls.append(payload)
            body="natural reply\nSYNORA_REMEMBER=YES" if any(m["content"]==DECISION_PROMPT_V2 for m in payload["messages"]) else "ordinary reply"
            return {"choices":[{"finish_reason":"stop","message":{"content":body}}],"usage":{"prompt_tokens":12,"completion_tokens":8,"total_tokens":20}}
        with patch("synora.shared_model_gateway.grant_active",return_value=True):
            stop,thread=start(self.gwroot,"synthetic",complete,self.grant,peer=lambda *args:True)
            try:
                router=configure(self.chat,self.config,allow_network=True)
                choices=ChatChoices(self.chat,{"room":self.other,"human":self.human,"after_chat_event":0,"principals":["shared"]},self.a)
                auto=Autonomy(choices);choices.autonomy=auto
                router.autonomy=auto;router.private.autonomy=auto
                auto.set_enabled(self.other,self.human,True)
                msg=self.chat.send(self.other,self.human,"new preference","auto",target=self.a)
                event=self.chat.store.events()[-1]
                result=await router.handle(event)
                self.assertEqual(len(calls),1)
                self.assertNotIn("response_format",calls[0])
                self.assertEqual(calls[0]["max_tokens"],128)
                self.assertTrue(any(m["content"]==DECISION_PROMPT_V2 for m in calls[0]["messages"]))
                self.assertEqual(self.chat.history(self.other,self.human)[-1]["body"],"natural reply")
                self.assertEqual(choices.next_selection()["message_seq"],msg["seq"])
                self.assertEqual(await router.handle(event),result)
                self.assertEqual(len(calls),1)
                auto.set_enabled(self.other,self.human,False)
                self.chat.send(self.other,self.human,"ordinary","plain",target=self.a)
                await router.handle(self.chat.store.events()[-1])
                self.assertEqual(len(calls),2)
                self.assertNotIn("response_format",calls[1])
                self.assertEqual(self.chat.history(self.other,self.human)[-1]["body"],"ordinary reply")
                self.assertEqual(len(router.private.runtimes[self.a].store.usage()),2)
            finally:
                stop.set();thread.join(3)


    async def test_native_decision_autonomy_only_real_socket(self):
        from synora.chat_choices import ChatChoices
        from synora.chat_autonomy import Autonomy
        from synora.decision_envelope import request_fields
        from synora.shared_model_gateway import request
        mode="synora_reply_v1:strict"
        self.config["providers"]["shared"]["decision_envelope"]=mode
        calls=[];ordinary=[]
        def complete(payload):
            ordinary.append(payload)
            return {"choices":[{"finish_reason":"stop","message":{"content":"ordinary"}}],"usage":{}}
        def envelope(payload):
            calls.append(payload)
            yes=len(calls)==1
            return {"choices":[{"finish_reason":"tool_calls","message":{"content":None,
                "tool_calls":[{"id":"test-call","type":"function","function":{"name":"synora_reply_v1",
                "arguments":json.dumps({"reply":"native natural reply","remember":yes})}}]}}],
                "usage":{"total_tokens":20}}
        with patch("synora.shared_model_gateway.grant_active",return_value=True) as grant:
            stop,thread=start(self.gwroot,"synthetic",complete,self.grant,peer=lambda *a:True,
                              envelope_mode=mode,envelope_complete=envelope)
            try:
                self.assertTrue(probe(self.gwroot/"provider.sock","synthetic"))
                self.assertTrue(probe(self.gwroot/"provider.sock","synthetic",envelope=mode))
                self.assertFalse(probe(self.gwroot/"provider.sock","synthetic",envelope="synora_reply_v1:forced"))
                self.assertEqual(calls+ordinary,[])
                router=configure(self.chat,self.config,allow_network=True)
                choices=ChatChoices(self.chat,{"room":self.other,"human":self.human,"after_chat_event":0,"principals":["shared"]},self.a)
                auto=Autonomy(choices);choices.autonomy=auto
                router.autonomy=auto;router.private.autonomy=auto
                auto.set_enabled(self.other,self.human,True)
                msg=self.chat.send(self.other,self.human,"new preference","native-yes",target=self.a)
                event=self.chat.store.events()[-1]
                receipt=await router.handle(event)
                self.assertEqual(len(calls),1)
                self.assertEqual(calls[0]["tools"],request_fields(strict=True)["tools"])
                self.assertEqual(calls[0]["tool_choice"],request_fields(strict=True)["tool_choice"])
                self.assertNotIn("response_format",calls[0])
                self.assertEqual(calls[0]["max_tokens"],128)
                self.assertEqual(self.chat.history(self.other,self.human)[-1]["body"],"native natural reply")
                self.assertEqual(choices.next_selection()["message_seq"],msg["seq"])
                self.assertEqual(await router.handle(event),receipt)
                self.assertEqual(len(calls),1)
                msg=self.chat.send(self.other,self.human,"hello","native-no",target=self.a)
                await router.handle(self.chat.store.events()[-1])
                self.assertEqual(len(calls),2)
                self.assertEqual(choices.statuses(self.other,self.human)[0],{"message_seq":msg["seq"],"decision":"no","stage":None})
                auto.set_enabled(self.other,self.human,False)
                self.chat.send(self.other,self.human,"ordinary","ordinary",target=self.a)
                await router.handle(self.chat.store.events()[-1])
                self.assertEqual(len(ordinary),1);self.assertNotIn("tools",ordinary[0])
                self.assertEqual(self.chat.history(self.other,self.human)[-1]["body"],"ordinary")
                # Even the configured provider's explicit ordinary structured route
                # is unchanged (used by older saved chat requests).
                p=router.private.runtimes[self.a].providers["shared"]
                from synora.shared_model_gateway import SharedGatewayProvider
                await SharedGatewayProvider(p.name,p.model,p.path,max_tokens=p.max_tokens,structured=True).complete_once(
                    [{"role":"user","content":"legacy"}],request_id="e"*32)
                self.assertEqual(ordinary[-1]["response_format"],{"type":"json_object"})
                self.assertNotIn("tools",ordinary[-1])
                grant.return_value=False
                self.assertFalse(probe(self.gwroot/"provider.sock","synthetic",envelope=mode))
                with self.assertRaises((RuntimeError,OSError)):
                    await asyncio.to_thread(request,self.gwroot/"provider.sock",{"id":"f"*32,"model":"synthetic",
                        "messages":[{"role":"user","content":"denied"}],"max_tokens":128,"structured":False,"decision_envelope":mode})
                self.assertEqual(len(calls),2)
            finally:stop.set();thread.join(3)
