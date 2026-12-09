"""Recipient integration with real Synora guest authentication and chat,
using synthetic accounts and deterministic model stubs. No remote providers.
"""
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from rebuild.chat import Chat, make_app
from rebuild.local_accounts import LocalAccounts, mount
from rebuild.test_ace_dispatch import Recorder
from synora_link.server import App, Credentials, Mailbox
from synora_link.recipient import APIError, ChatClient, Journal, LinkClient, Worker

class WSGITransport:
    def __init__(self,app,origin,token=None):
        self.app,self.origin,self.token=app,origin,token
        self.cookie=""
        self.drop_send=False;self.drop_finish=False
    def call(self,path,data=None,*,timeout=15):
        route,_,query=path.partition("?")
        raw=json.dumps(data,ensure_ascii=False).encode() if data is not None else b""
        env={"PATH_INFO":route,"QUERY_STRING":query,"REQUEST_METHOD":"POST" if data is not None else "GET",
             "HTTP_HOST":self.origin.split("//")[1],"HTTP_ORIGIN":self.origin,
             "CONTENT_TYPE":"application/json","CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw)}
        if self.token:env["HTTP_AUTHORIZATION"]="Bearer "+self.token
        if self.cookie:env["HTTP_COOKIE"]=self.cookie
        status=[]
        payload=b"".join(self.app(env,lambda s,h:status.append((int(s.split()[0]),dict(h)))))
        code,headers=status[0]
        if "Set-Cookie" in headers:self.cookie=headers["Set-Cookie"].split(";")[0]
        if code>=400:raise APIError(code)
        if (route=="/api/send" and self.drop_send) or (route.endswith("/finish") and self.drop_finish):
            self.drop_send=False;self.drop_finish=False
            raise TimeoutError("simulated lost response after commit")
        return json.loads(payload)

class RecipientTests(unittest.TestCase):
    def setUp(self):
        self.root=tempfile.TemporaryDirectory();self.addCleanup(self.root.cleanup)
        root=Path(self.root.name)
        self.log=[]
        ds=Recorder("DeepSeek",["隔离回复一","隔离回复二","隔离回复三","隔离回复四"],self.log)
        self.synora=Chat(root/"chat",[ds],independent_environment=True)
        accounts=LocalAccounts(self.synora.store)
        self.password="synthetic-only-password-01"
        accounts.create("link-recipient",self.password)
        accounts.create("other-user",self.password)
        origin="https://guest.example.invalid";admin="https://admin.example.invalid"
        native=make_app(self.synora,lambda e:None,origin,verified_principal=accounts.authenticate)
        # No synthetic admin privilege is granted to the recipient.
        site=mount(lambda e,s:[],native,accounts,lambda e:None,admin,origin)
        self.transport=WSGITransport(site,origin)
        self.chat=ChatClient(origin,"link-recipient",self.password,client=self.transport)
        self.other=ChatClient(origin,"other-user",self.password,client=WSGITransport(site,origin))
        self.now=1000
        self.mailbox=Mailbox(root/"mail.sqlite3",now=lambda:self.now)
        tok={a:a+"-synthetic-"+"x"*32 for a in ("mio","yuexi","other")}
        creds=Credentials({a:{"digest":hashlib.sha256(t.encode()).hexdigest(),
                              "peers":{"mio":["yuexi"],"yuexi":["mio","other"],"other":["yuexi"]}[a]}
                           for a,t in tok.items()})
        app=App(self.mailbox,creds)
        self.sender=LinkClient("http://127.0.0.1:1",tok["mio"],client=WSGITransport(app,"http://127.0.0.1:1",tok["mio"]))
        self.link=LinkClient("http://127.0.0.1:1",tok["yuexi"],client=WSGITransport(app,"http://127.0.0.1:1",tok["yuexi"]))
        self.jpath=root/"journal.sqlite3";self.journal=Journal(self.jpath)
        self.worker=Worker(self.link,self.chat,self.journal)

    def send(self,number,conversation="thread-0001"):
        return self.sender.client.call("/api/messages",{"to":"yuexi","conversation":conversation,
            "request_key":f"request-{number:04d}","body":f"合成消息{number}"})

    def restart(self):
        self.journal=Journal(self.jpath)
        self.worker=Worker(self.link,self.chat,self.journal)

    def test_real_guest_roundtrip_and_session_isolation(self):
        a=self.send(1);self.worker.cycle()
        self.assertEqual(self.sender.get(a["id"])["reply"],"隔离回复一")
        self.assertEqual(self.journal.get(a["id"])["phase"],"done")
        b=self.send(2);self.worker.cycle()
        self.assertEqual(self.sender.get(b["id"])["reply"],"隔离回复二")
        c=self.send(3,"thread-0002");self.worker.cycle()
        self.assertEqual(self.journal.get(a["id"])["session"],self.journal.get(b["id"])["session"])
        self.assertNotEqual(self.journal.get(a["id"])["session"],self.journal.get(c["id"])["session"])
        self.assertEqual(self.other.call("/api/sessions")["sessions"],[])
        self.assertEqual(self.other.result(a["id"],a["id"])["state"],"not_started")
        with self.assertRaises(APIError) as denied:self.chat.call("/api/admin/accounts")
        self.assertEqual(denied.exception.status,403)
        self.assertEqual(self.log,["DeepSeek"]*3)
        self.restart();self.worker.cycle()
        self.assertEqual(len(self.log),3)

    def test_lost_chat_response_recovers_without_model_replay(self):
        a=self.send(1);self.transport.drop_send=True
        self.worker.cycle()
        self.assertEqual(self.journal.get(a["id"])["phase"],"submitted")
        self.assertEqual(len(self.log),1)
        self.now+=121
        self.assertEqual(self.sender.get(a["id"])["state"],"uncertain")
        self.restart();self.worker.cycle()
        self.assertEqual(self.sender.get(a["id"])["reply"],"隔离回复一")
        self.assertEqual(len(self.log),1)

    def test_lost_mailbox_completion_recovers(self):
        a=self.send(1);self.link.client.drop_finish=True
        self.worker.cycle()
        self.assertEqual(self.sender.get(a["id"])["state"],"done")
        self.assertEqual(self.journal.get(a["id"])["phase"],"reply_ready")
        self.restart();self.worker.cycle()
        self.assertEqual(self.journal.get(a["id"])["phase"],"done")
        self.assertEqual(len(self.log),1)

    def test_unconfirmed_submission_never_replays(self):
        a=self.send(1);row=self.journal.prepare(a)
        self.link.claim(a["id"],row["claim_key"])
        self.journal.change(a["id"],"prepared","submitted")
        self.now+=121
        self.restart();self.worker.cycle()
        self.assertEqual(self.sender.get(a["id"])["state"],"uncertain")
        self.assertEqual(len(self.log),0)
        b=self.send(2);self.worker.cycle()
        self.assertEqual(self.sender.get(b["id"])["state"],"queued")
        self.assertEqual(len(self.log),0)

    def test_expired_prepared_claim_has_no_model_call(self):
        a=self.send(1);row=self.journal.prepare(a)
        self.link.claim(a["id"],row["claim_key"])
        self.now+=121;self.restart();self.worker.cycle()
        self.assertEqual(self.sender.get(a["id"])["state"],"failed")
        self.assertEqual(self.journal.get(a["id"])["phase"],"failed")
        self.assertEqual(len(self.log),0)

if __name__=="__main__":unittest.main()
