import io
import json
import tempfile
import unittest
import uuid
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
