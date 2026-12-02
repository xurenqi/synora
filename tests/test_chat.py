import tempfile
import unittest
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import json
from synora import Store, Conflict
from synora.chat import Chat
from synora.chat_web import make_handler

class ChatTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)/"test.db"
        self.store=Store(self.path)
        self.chat=Chat(self.store)
        self.a=self.chat.member("甲")
        self.b=self.chat.member("乙","ai")
        self.c=self.chat.member("丙")
        self.room=self.chat.room("测试群",[self.a,self.b])
        self.other=self.chat.room("另一个群",[self.c])

    def test_identity_and_room_isolation(self):
        tok=self.chat.issue_session(self.a)
        self.assertEqual(self.chat.authenticate(tok)["id"],self.a)
        self.assertEqual(len(self.chat.rooms(self.a)),1)
        with self.assertRaises(PermissionError):
            self.chat.history(self.other,self.a)
        with self.assertRaises(PermissionError):
            self.chat.send(self.other,self.a,"forbidden","a")
        with self.assertRaises(PermissionError):
            self.chat.members(self.room,self.c)
        self.chat.revoke_session(tok)
        with self.assertRaises(PermissionError):
            self.chat.authenticate(tok)

    def test_messages_and_event_atomicity(self):
        m=self.chat.send(self.room,self.a,"测试","x")
        self.assertEqual(self.chat.send(self.room,self.a,"测试","x"),m)
        with self.assertRaises(Conflict):
            self.chat.send(self.room,self.a,"改动","x")
        events=self.store.events()
        self.assertEqual(len(events),1)
        self.assertEqual(events[0]["payload"]["message_seq"],m["seq"])
        reopened=Chat(Store(self.path))
        self.assertEqual(reopened.history(self.room,self.b)[0]["body"],"测试")

    def test_reply_and_pagination(self):
        m=self.chat.send(self.room,self.a,"一","1")
        other=self.chat.send(self.other,self.c,"private","1")
        with self.assertRaises(ValueError):
            self.chat.send(self.room,self.a,"bad","2",other["seq"])
        n=self.chat.send(self.room,self.b,"二","2",m["seq"])
        self.assertEqual(self.chat.history(self.room,self.a,after=m["seq"])[0]["seq"],n["seq"])
        self.assertEqual(self.chat.history(self.room,self.a,before=n["seq"])[0]["seq"],m["seq"])
        self.assertEqual(self.chat.history(self.room,self.a,limit=1)[0]["seq"],n["seq"])

    def test_removal_denies_access(self):
        self.chat.remove_member(self.room,self.b)
        with self.assertRaises(PermissionError):
            self.chat.history(self.room,self.b)
        self.chat.add_member(self.room,self.b)
        self.assertEqual(len(self.chat.members(self.room,self.b)),2)

    def test_http_auth_origin_and_sender(self):
        # Bind a transient local port and replace the initial handler with the actual port.
        with ThreadingHTTPServer(("127.0.0.1",0),make_handler(self.chat,0)) as server:
            port=server.server_address[1]
            server.RequestHandlerClass=make_handler(self.chat,port)
            worker=Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                base=f"http://127.0.0.1:{port}"
                tok=self.chat.issue_session(self.a)
                def request(path,body=None,token=tok,origin=base,host=None):
                    h={"Origin":origin}
                    if token is not None:h["Authorization"]="Bearer "+token
                    if host:h["Host"]=host
                    if body is not None:h["Content-Type"]="application/json"
                    req=Request(base+path,headers=h,data=json.dumps(body).encode() if body is not None else None)
                    try:
                        with urlopen(req,timeout=4) as res:
                            return res.status,res.read()
                    except HTTPError as error:
                        with error:
                            return error.code,error.read()
                self.assertEqual(request("/",token=None)[0],200)
                self.assertEqual(request("/api/rooms",token=None)[0],401)
                self.assertEqual(request("/api/me",host="other.invalid")[0],403)
                self.assertEqual(request("/api/messages?room="+self.other)[0],403)
                body={"room":self.room,"body":"hello","request":"r1"}
                self.assertEqual(request("/api/messages",body,origin="https://other.invalid")[0],403)
                self.assertEqual(request("/api/messages",{**body,"sender":self.b})[0],400)
                status,raw=request("/api/messages",body)
                self.assertEqual(status,200)
                self.assertEqual(json.loads(raw)["sender"],self.a)
                self.assertEqual(request("/api/messages",{**body,"body":"different"})[0],409)
                self.assertEqual(len(json.loads(request("/api/messages?room="+self.room)[1])),1)
            finally:
                server.shutdown()
                worker.join(3)

if __name__=="__main__":
    unittest.main()
