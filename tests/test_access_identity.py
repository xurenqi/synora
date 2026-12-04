import json
import tempfile
import time
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from synora.chat import Chat
from synora.store import Store
from synora.chat_web import make_handler
from synora.access_identity import AccessIdentity
from synora.model_setup import ModelSetup
try:
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
except ImportError:
    jwt=None

@unittest.skipIf(jwt is None,"optional Access dependencies not installed")
class AccessTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.chat=Chat(Store(Path(tmp.name)/"test.db"))
        self.member=self.chat.member("Owner")
        self.ai=self.chat.member("Demo AI","ai")
        self.second=self.chat.member("Other member")
        self.setup_root=Path(tmp.name)/"setup"
        self.setup_root.mkdir(mode=0o700)
        self.setup=ModelSetup(self.setup_root,self.member)
        self.room=self.chat.room("Preview",[self.member,self.ai])
        self.origin="https://chat.example.invalid"
        self.issuer="https://example.cloudflareaccess.com"
        self.audience="a"*64
        self.email="owner@example.invalid"
        self.private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        key=self.private.public_key()
        class Keys:
            def get_signing_key_from_jwt(self,token):
                return SimpleNamespace(key=key)
        self.access=AccessIdentity(self.chat,{"issuer":self.issuer,"audience":self.audience,
              "members":{self.email:self.member,"member@example.invalid":self.second}},key_client=Keys())
        self.server=ThreadingHTTPServer(("127.0.0.1",0),make_handler(self.chat,0,self.origin,access=self.access,preview=True,model_setup=self.setup))
        thread=Thread(target=self.server.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join,3)
        self.addCleanup(self.server.shutdown)

    def token(self,**changes):
        now=int(time.time())
        claims={"iss":self.issuer,"aud":[self.audience],"sub":"test-subject","email":self.email,
                "type":"app","iat":now-1,"exp":now+300}
        claims.update(changes)
        return jwt.encode(claims,self.private,algorithm="RS256",headers={"kid":"test"})

    def request(self,path,token=None,body=None,extra=None):
        conn=HTTPConnection("127.0.0.1",self.server.server_address[1],timeout=5)
        headers={"Host":"chat.example.invalid","Origin":self.origin}
        if token: headers["Cf-Access-Jwt-Assertion"]=token
        if body is not None: headers["Content-Type"]="application/json"
        headers.update(extra or {})
        try:
            conn.request("POST" if body is not None else "GET",path,json.dumps(body) if body is not None else None,headers)
            res=conn.getresponse()
            return res.status,res.read().decode()
        finally:
            conn.close()

    def test_verified_identity_and_preview(self):
        t=self.token()
        status,body=self.request("/",t)
        self.assertEqual(status,200)
        self.assertIn('data-access="true"',body)
        self.assertIn('data-preview="true"',body)
        self.assertEqual(json.loads(self.request("/api/me",t)[1])["id"],self.member)
        self.assertEqual(json.loads(self.request("/api/rooms",t)[1])[0]["id"],self.room)
        msg={"room":self.room,"body":"Hello","request":"demo","target":None}
        self.assertEqual(self.request("/api/messages",t,msg)[0],200)
        self.assertEqual(self.request("/api/messages",t,{**msg,"request":"target","target":self.ai})[0],409)
        self.assertEqual(len(self.chat.history(self.room,self.member)),1)
        self.assertEqual(self.request("/api/login",t,{"token":"anything"})[0],404)

    def test_missing_forged_expired_and_wrong_claims(self):
        bearer=self.chat.issue_session(self.member)
        self.assertEqual(self.request("/")[0],401)
        self.assertEqual(self.request("/api/me",extra={"Authorization":"Bearer "+bearer,"Cf-Access-Authenticated-User-Email":self.email})[0],401)
        for changes in ({"email":"other@example.invalid"},{"iss":"https://other.cloudflareaccess.com"},
                        {"aud":["b"*64]},{"exp":int(time.time())-60},{"sub":""},{"type":"identity"}):
            self.assertEqual(self.request("/api/me",self.token(**changes))[0],401)
        fake=jwt.encode({"email":self.email},"bad-signature-secret-which-is-not-a-real-key",algorithm="HS256",headers={"kid":"test"})
        self.assertEqual(self.request("/api/me",fake)[0],401)
        self.assertEqual(self.request("/api/messages",self.token(),{},extra={"Origin":"https://wrong.invalid"})[0],403)

    def test_profile_and_read_endpoints(self):
        t=self.token()
        m=self.chat.send(self.room,self.ai,"demo message","demo-read")
        self.assertEqual(json.loads(self.request("/api/rooms",t)[1])[0]["unread"],1)
        self.assertEqual(self.request("/api/read",t,{"room":self.room,"seq":m["seq"]})[0],200)
        self.assertEqual(json.loads(self.request("/api/rooms",t)[1])[0]["unread"],0)
        self.assertEqual(self.request("/api/profile",t,{"name":"My new name","member":self.ai})[0],400)
        self.assertEqual(self.request("/api/profile",t,{"name":"My new name"})[0],200)
        self.assertEqual(json.loads(self.request("/api/me",t)[1])["name"],"My new name")
        self.assertEqual(self.request("/api/profile",body={"name":"Not allowed"})[0],401)
        self.assertEqual(self.request("/api/read",t,{"room":"not-member","seq":m["seq"]})[0],403)

    def test_group_management_http(self):
        t=self.token()
        created=self.request("/api/room/create",t,{"name":"New Group","request":"b"*32})
        self.assertEqual(created[0],200)
        room=json.loads(created[1])["id"]
        self.assertEqual(self.request("/api/room/rename",t,{"room":room,"name":"Renamed"})[0],200)
        self.assertEqual(self.request("/api/room/rename",t,{"room":self.room,"name":"Unauthorized"})[0],403)
        self.assertEqual(self.request("/api/room/create",body={"name":"Anonymous","request":"c"*32})[0],401)
        self.assertEqual(self.request("/api/room/create",t,{"name":"Spoof","request":"d"*32,"member":self.ai})[0],400)
        self.assertEqual(self.request("/api/room/leave",t,{"room":room})[0],409)
        self.assertEqual(json.loads(self.request("/api/invitations",t)[1]),[])

    def test_owner_only_write_only_model_setup(self):
        t=self.token()
        other=self.token(email="member@example.invalid")
        self.assertIs(json.loads(self.request("/api/me",t)[1])["model_settings"],True)
        self.assertNotIn("model_settings",json.loads(self.request("/api/me",other)[1]))
        self.assertIn('id="modelSettings"',self.request("/",t)[1])
        fake="sk-synthetic-fixture-000001"
        body={"key":fake,"replace":False}
        self.assertEqual(self.request("/settings/models")[0],401)
        self.assertEqual(self.request("/api/settings/models",other)[0],403)
        self.assertEqual(self.request("/api/settings/models",other,body)[0],403)
        self.assertEqual(self.request("/api/settings/models",t,body,extra={"Origin":"https://wrong.invalid"})[0],403)
        self.assertEqual(self.request("/settings/models",t)[0],200)
        self.assertFalse(json.loads(self.request("/api/settings/models",t)[1])["configured"])
        self.assertEqual(self.request("/api/settings/models?key=bad",t)[0],400)
        self.assertEqual(self.request("/api/settings/models",t,{"key":"bad","replace":False})[0],400)
        status,response=self.request("/api/settings/models",t,body)
        self.assertEqual(status,200)
        self.assertTrue(json.loads(response)["configured"])
        self.assertNotIn(fake,response)
        self.assertNotIn(fake,self.request("/api/settings/models",t)[1])
        self.assertNotIn(fake,self.request("/settings/models",t)[1])
        self.assertEqual((self.setup_root/"deepseek.key").stat().st_mode&0o777,0o600)
        self.assertEqual(self.request("/api/settings/models",t,body)[0],409)
        self.assertEqual(self.request("/api/settings/models",t,{"key":"sk-synthetic-fixture-000002","replace":True})[0],200)
        self.assertEqual(self.chat.store.usage(),[])
