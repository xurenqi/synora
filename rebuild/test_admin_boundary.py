import io
import json
import tempfile
import unittest
import uuid
import time
from types import SimpleNamespace
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from rebuild.host import AccessAuth
from rebuild.chat import Chat,make_app
from rebuild.test_chat import Capture

class AdminBoundaryTests(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.provider=Capture()
        self.provider.name="DeepSeek"
        self.qwen=Capture();self.qwen.name="Qwen"
        self.chat=Chat(root.name,[self.provider,self.qwen])
        self.private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        self.issuer="https://test-team.cloudflareaccess.com"
        self.audience="a"*64
        keys=SimpleNamespace(get_signing_key_from_jwt=lambda token:SimpleNamespace(key=self.private.public_key()))
        self.auth=AccessAuth(self.issuer,self.audience,"owner@example.test",key_client=keys,guest_emails=["friend@example.test"])
        self.app=make_app(self.chat,self.auth,"https://example.test",verified_principal=self.auth.authenticate)
    def request(self,path,user=None,method="GET",body=None,claims=None):
        raw=json.dumps(body).encode() if body is not None else b""
        env={"PATH_INFO":path,"REQUEST_METHOD":method,"CONTENT_LENGTH":str(len(raw)),"CONTENT_TYPE":"application/json","wsgi.input":io.BytesIO(raw),"HTTP_ORIGIN":"https://example.test",
             "HTTP_CF_ACCESS_AUTHENTICATED_USER_EMAIL":"owner@example.test","HTTP_X_ADMIN":"true"}
        if user:
            base={"iss":self.issuer,"aud":[self.audience],"sub":user+"-subject","email":user+"@example.test",
                  "type":"app","iat":int(time.time()),"exp":int(time.time())+120}
            token=jwt.encode({**base,**(claims or {})},self.private,algorithm="RS256",headers={"kid":"fixture"})
            env["HTTP_CF_ACCESS_JWT_ASSERTION"]=token
        status=[]
        data=b"".join(self.app(env,lambda s,h:status.append(s)))
        return int(status[0].split()[0]),data

    def test_owner_admin_guest_chat_and_forged_role(self):
        self.assertEqual(self.request("/admin")[0],401)
        self.assertEqual(self.request("/admin","uninvited")[0],401)
        self.assertEqual(self.request("/admin","friend")[0],403)
        self.assertEqual(self.request("/admin/","friend")[0],403)
        self.assertEqual(self.request("/admin","friend",claims={"admin":True,"role":"owner"})[0],403)
        self.assertEqual(self.request("/admin","owner",claims={"aud":["b"*64]})[0],401)
        status,html=self.request("/admin","owner")
        self.assertEqual(status,200)
        self.assertIn(b'data-view="admin" data-admin="true"',html)
        status,html=self.request("/","owner")
        self.assertIn(b'data-view="chat" data-admin="true"',html)
        status,html=self.request("/","friend")
        self.assertEqual(status,200)
        self.assertIn(b'data-view="chat" data-admin="false"',html)
        for path in ("/api/settings","/api/ace","/api/feedback","/api/state","/api/state/live",
                     "/api/state/history","/api/layers","/api/cognition/manage","/api/cognition/prompts",
                     "/api/cognition/view/none/0","/api/observe/"+"a"*32+"/"+"b"*32,"/api/new-management"):
            with self.subTest(path=path):
                self.assertEqual(self.request(path,"friend")[0],403)
                self.assertEqual(self.request(path,"friend","POST",{})[0],403)
        self.assertEqual(self.request("/api/ace","owner")[0],200)
        self.assertEqual(self.request("/api/cognition/manage","owner")[0],200)
        self.assertEqual(self.provider.requests,[])

    def test_guest_has_separate_chat_and_export_cannot_include_details(self):
        owner=self.chat.create("owner-subject","private")
        self.chat.send("owner-subject",owner,uuid.uuid4().hex,"DeepSeek","private example")
        status,data=self.request("/api/sessions","friend")
        self.assertEqual(status,200)
        self.assertEqual(json.loads(data)["sessions"],[])
        self.assertEqual(json.loads(data)["providers"],["DeepSeek"])
        self.assertEqual(json.loads(self.request("/api/sessions","owner")[1])["providers"],["DeepSeek","Qwen"])
        status,data=self.request("/api/sessions","friend","POST",{"title":"friend"})
        self.assertEqual(status,201)
        sid=json.loads(data)["id"]
        self.assertEqual(self.request("/api/send","friend","POST",{"session":sid,"id":uuid.uuid4().hex,"provider":"Qwen","text":"hello"})[0],403)
        self.assertEqual(self.qwen.requests,[])
        self.assertEqual(self.request("/api/send","friend","POST",{"session":sid,"id":uuid.uuid4().hex,"provider":"DeepSeek","text":"hello"})[0],200)
        self.assertEqual(self.request("/api/send","owner","POST",{"session":owner,"id":uuid.uuid4().hex,"provider":"Qwen","text":"owner choice"})[0],200)
        self.assertEqual(self.request("/api/history/"+owner,"friend")[0],404)
        self.assertEqual(self.request("/api/history/"+sid,"owner")[0],404)
        self.assertEqual(self.request("/api/sessions/export","friend","POST",{"session":sid,"include_details":True})[0],403)
        status,data=self.request("/api/sessions/export","friend","POST",{"session":sid,"include_details":False})
        self.assertEqual(status,200)
        self.assertFalse(json.loads(data)["includes_details"])
        self.assertNotIn(b"private example",data)
        self.assertEqual(self.request("/api/sessions/export","friend","POST",{"session":owner,"include_details":False})[0],404)

    def test_guest_public_progress_only(self):
        private=self.chat.create("owner-subject","private")
        pturn=uuid.uuid4().hex
        self.chat.send("owner-subject",private,pturn,"DeepSeek","private text")
        sid=self.chat.create("friend-subject","friend")
        turn=uuid.uuid4().hex
        path="/api/progress/"+sid+"/"+turn
        self.assertEqual(self.request(path)[0],401)
        status,data=self.request(path,"friend")
        self.assertEqual(status,200)
        self.assertEqual(json.loads(data),{"state":"not_started","answer":None,"elapsed":None})
        self.chat.send("friend-subject",sid,turn,"DeepSeek","hello")
        status,data=self.request(path,"friend")
        self.assertEqual(status,200)
        info=json.loads(data)
        self.assertEqual(set(info),{"state","answer","elapsed"})
        self.assertEqual(info["state"],"done")
        self.assertIsInstance(info["answer"],str)
        self.assertEqual(self.request("/api/observe/"+sid+"/"+turn,"friend")[0],403)
        self.assertEqual(self.request("/api/progress/"+private+"/"+pturn,"friend")[0],404)
        self.assertEqual(self.request(path,"owner")[0],404)
        self.assertEqual(self.request("/api/progress/"+sid+"/bad","friend")[0],400)
        self.assertEqual(self.request(path,"friend","POST",{})[0],403)

if __name__=="__main__": unittest.main()
