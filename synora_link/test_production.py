"""Production owner setup authorization and scoped credential regression."""
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from synora_link.production import AccessGate, ProductionApp, LINK_ORIGIN, CHAT_ORIGIN, CHAT_USER

class ProductionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.log=[]
        outer=self
        class FakeChat:
            def __init__(self,origin,name,password):
                outer.log.append((origin,name))
                self.password=password
            def ensure_ready(self):
                if self.password!="synthetic-password-123":raise ValueError("login failed")
        self.app=ProductionApp(self.root,lambda env:env.get("test.owner") is True,chat_factory=FakeChat)

    def call(self,path,body=None,*,owner=False,bearer=None,origin=LINK_ORIGIN):
        raw=json.dumps(body).encode() if body is not None else b""
        env={"PATH_INFO":path,"REQUEST_METHOD":"POST" if body is not None else "GET",
             "HTTP_ORIGIN":origin,"CONTENT_TYPE":"application/json","CONTENT_LENGTH":str(len(raw)),
             "wsgi.input":io.BytesIO(raw),"test.owner":owner}
        if bearer:env["HTTP_AUTHORIZATION"]="Bearer "+bearer
        status=[]
        result=b"".join(self.app(env,lambda s,h:status.append((int(s.split()[0]),dict(h)))))
        self.assertEqual(status[0][1]["Cache-Control"],"no-store")
        return status[0][0],json.loads(result) if status[0][1]["Content-Type"].startswith("application/json") else result

    def test_owner_boundary_and_rotation(self):
        action={"participant":"mio","action":"issue"}
        self.assertEqual(self.call("/admin/api/credential",action)[0],401)
        self.assertEqual(self.call("/admin/api/credential",action,owner=True,origin="https://other.invalid")[0],403)
        self.assertEqual(self.call("/admin/",owner=True)[0],200)
        first=self.call("/admin/api/credential",action,owner=True)[1]["token"]
        self.assertEqual(self.call("/api/me",bearer=first)[1]["participant"],"mio")
        self.assertEqual(self.call("/admin/api/state",bearer=first)[0],401)
        self.assertEqual(self.call("/admin/api/credential",{"participant":"yuexi","action":"issue"},owner=True)[0],400)
        second=self.call("/admin/api/credential",action,owner=True)[1]["token"]
        self.assertNotEqual(first,second)
        self.assertEqual(self.call("/api/me",bearer=first)[0],401)
        self.assertEqual(self.call("/api/me",bearer=second)[0],200)
        self.assertEqual(self.call("/admin/api/credential",{"participant":"mio","action":"revoke"},owner=True)[0],200)
        self.assertEqual(self.call("/api/me",bearer=second)[0],401)
        self.assertNotIn(first.encode(),(self.root/"identities.sqlite3").read_bytes())

    def test_recipient_setup_pause_and_scope(self):
        bad={"action":"configure","password":"incorrect-password"}
        self.assertEqual(self.call("/admin/api/recipient",bad,owner=True)[0],400)
        self.assertFalse((self.root/"recipient.json").exists())
        good={"action":"configure","password":"synthetic-password-123"}
        self.assertEqual(self.call("/admin/api/recipient",good)[0],401)
        self.assertEqual(self.call("/admin/api/recipient",good,owner=True)[1],{"ok":True})
        self.assertEqual(self.log,[(CHAT_ORIGIN,CHAT_USER)]*2)
        cfg=json.loads((self.root/"recipient.json").read_text())
        self.assertEqual((self.root/"recipient.json").stat().st_mode&0o777,0o600)
        self.assertEqual(self.call("/api/me",bearer=cfg["link_token"])[1]["participant"],"yuexi")
        self.assertNotIn("chat_password",self.call("/admin/api/state",owner=True)[1])
        self.assertEqual(self.call("/admin/api/recipient",{"action":"pause"},owner=True)[1],{"ok":True})
        self.assertFalse((self.root/"recipient.json").exists())
        self.assertEqual(self.call("/api/me",bearer=cfg["link_token"])[0],401)

    def test_signed_access_audience(self):
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        issuer="https://test.cloudflareaccess.com";aud="a"*64
        class Keys:
            def get_signing_key_from_jwt(self,token):return SimpleNamespace(key=key.public_key())
        gate=AccessGate(issuer,aud,key_client=Keys())
        claims={"iss":issuer,"aud":[aud],"iat":int(time.time()),"exp":int(time.time())+60,
                "sub":"synthetic","email":"test@example.invalid","type":"app"}
        def check(**changes):
            token=jwt.encode({**claims,**changes},key,algorithm="RS256",headers={"kid":"fixture"})
            return gate({"HTTP_CF_ACCESS_JWT_ASSERTION":token})
        self.assertTrue(check())
        self.assertFalse(check(aud=["b"*64]))
        self.assertFalse(check(iss="https://other.cloudflareaccess.com"))
        self.assertFalse(check(exp=int(time.time())-1))
        self.assertFalse(check(type="service"))
        self.assertFalse(gate({"HTTP_CF_ACCESS_AUTHENTICATED_USER_EMAIL":"test@example.invalid"}))

if __name__=="__main__":unittest.main()
