import hashlib
import io
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from synora_link.server import App, Credentials, Mailbox

class LinkTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"link.sqlite3";self.clock=1000
        self.tokens={name:(name+"-synthetic-credential-"+"x"*32) for name in ("mio","yuexi","other")}
        self.creds=Credentials({name:{"digest":hashlib.sha256(token.encode()).hexdigest(),
            "peers":{"mio":["yuexi"],"yuexi":["mio"],"other":[]}[name]}
            for name,token in self.tokens.items()})
        self.store=Mailbox(self.path,now=lambda:self.clock)
        self.app=App(self.store,self.creds)

    def call(self,who,method,path,data=None):
        route,_,query=path.partition("?")
        raw=json.dumps(data,ensure_ascii=False).encode() if data is not None else b""
        env={"PATH_INFO":route,"REQUEST_METHOD":method,"QUERY_STRING":query,"CONTENT_TYPE":"application/json",
             "CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw)}
        if who is not None:env["HTTP_AUTHORIZATION"]="Bearer "+self.tokens.get(who,"invalid")
        status=[]
        result=b"".join(self.app(env,lambda s,h:status.append((int(s.split()[0]),dict(h)))))
        return status[0][0],json.loads(result) if status[0][1]["Content-Type"].startswith("application/json") else result

    def send(self,body="独立通信测试",request="request-0001"):
        return self.call("mio","POST","/api/messages",{"to":"yuexi","conversation":"thread-0001","request_key":request,"body":body})

    def test_durable_roundtrip(self):
        code,msg=self.send();self.assertEqual(code,200)
        mid=msg["id"];self.assertEqual(msg["state"],"queued")
        self.app=App(Mailbox(self.path,now=lambda:self.clock),self.creds)
        self.assertEqual(self.call("yuexi","GET","/api/messages")[1]["messages"][0]["body"],"独立通信测试")
        self.assertTrue(self.call("yuexi","POST",f"/api/messages/{mid}/claim",{"claim_key":"claim-0001"})[1]["fresh"])
        self.assertFalse(self.call("yuexi","POST",f"/api/messages/{mid}/claim",{"claim_key":"claim-0001"})[1]["fresh"])
        finish={"claim_key":"claim-0001","state":"done","reply":"收到。"}
        first=self.call("yuexi","POST",f"/api/messages/{mid}/finish",finish)
        self.assertEqual(first[0],200)
        self.assertEqual(first,self.call("yuexi","POST",f"/api/messages/{mid}/finish",finish))
        self.assertEqual(self.call("mio","GET",f"/api/messages/{mid}")[1]["reply"],"收到。")
        self.assertNotIn("claim_key",first[1])

    def test_dedup_and_acl(self):
        _,first=self.send();self.assertEqual(first,self.send()[1])
        self.assertEqual(self.send("不同内容")[0],409)
        mid=first["id"]
        self.assertEqual(self.call("other","GET",f"/api/messages/{mid}")[0],404)
        self.assertEqual(self.call("other","GET","/api/messages")[1]["messages"],[])
        self.assertEqual(self.call("mio","POST",f"/api/messages/{mid}/claim",{"claim_key":"claim-0002"})[0],404)
        self.assertEqual(self.call("other","POST","/api/messages",{"to":"yuexi","conversation":"thread-0001","request_key":"request-0002","body":"test"})[0],403)
        self.assertEqual(self.call(None,"GET","/api/messages")[0],401)
        self.assertEqual(self.call("bad","GET","/api/messages")[0],401)
        self.assertEqual(self.call("mio","POST","/api/messages",{"sender":"yuexi","to":"yuexi","conversation":"thread-0001","request_key":"request-0002","body":"test"})[0],400)

    def test_lease_uncertainty_and_late_result(self):
        mid=self.send()[1]["id"]
        self.call("yuexi","POST",f"/api/messages/{mid}/claim",{"claim_key":"claim-0001"})
        self.clock+=121
        self.assertEqual(self.call("mio","GET",f"/api/messages/{mid}")[1]["state"],"uncertain")
        self.assertEqual(self.call("yuexi","POST",f"/api/messages/{mid}/claim",{"claim_key":"claim-0002"})[0],409)
        self.assertEqual(self.call("yuexi","POST",f"/api/messages/{mid}/finish",{"claim_key":"claim-0002","state":"done","reply":"bad"})[0],409)
        self.assertEqual(self.call("yuexi","POST",f"/api/messages/{mid}/finish",{"claim_key":"claim-0001","state":"done","reply":"late result"})[1]["state"],"done")

    def test_concurrent_claim(self):
        mid=self.send()[1]["id"]
        def claim(n):
            return self.call("yuexi","POST",f"/api/messages/{mid}/claim",{"claim_key":f"claim-{n:04d}"})[0]
        with ThreadPoolExecutor(max_workers=5) as pool:
            results=list(pool.map(claim,range(5)))
        self.assertEqual(results.count(200),1);self.assertEqual(results.count(409),4)

    def test_pagination_and_assets(self):
        for i in range(3):self.send(request=f"request-{i:04d}")
        page=self.call("mio","GET","/api/messages?box=sent&limit=2")[1]
        second=self.call("mio","GET","/api/messages?box=sent&limit=2&before="+page["next"])[1]
        self.assertEqual(len(page["messages"]),2);self.assertEqual(len(second["messages"]),1)
        self.assertEqual(len({m["id"] for m in page["messages"]+second["messages"]}),3)
        self.assertIsNone(second["next"])
        for asset in ("/","/style.css","/app.js","/favicon.svg"):
            self.assertEqual(self.call(None,"GET",asset)[0],200)

    def test_http_transport(self):
        from threading import Thread
        from urllib.request import Request,urlopen
        from wsgiref.simple_server import make_server
        with make_server("127.0.0.1",0,self.app) as server:
            worker=Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                base="http://127.0.0.1:"+str(server.server_port)
                with urlopen(base+"/health",timeout=3) as r:
                    self.assertEqual(json.load(r)["status"],"ok")
                def call(actor,route,body=None):
                    payload=json.dumps(body,ensure_ascii=False).encode() if body is not None else None
                    req=Request(base+route,data=payload,headers={
                        "Authorization":"Bearer "+self.tokens[actor],
                        "Content-Type":"application/json"})
                    with urlopen(req,timeout=3) as r:return json.load(r)
                message=call("mio","/api/messages",{"to":"yuexi","conversation":"http-0001","request_key":"http-0002","body":"实际HTTP投递"})
                mid=message["id"]
                self.assertEqual(call("yuexi","/api/messages")["messages"][0]["id"],mid)
                self.assertTrue(call("yuexi",f"/api/messages/{mid}/claim",{"claim_key":"http-0003"})["fresh"])
                call("yuexi",f"/api/messages/{mid}/finish",{"claim_key":"http-0003","state":"done","reply":"HTTP回执"})
                self.assertEqual(call("mio",f"/api/messages/{mid}")["reply"],"HTTP回执")
            finally:
                server.shutdown();worker.join(3)

    def test_bad_completion_and_input(self):
        mid=self.send()[1]["id"]
        self.assertEqual(self.call("yuexi","POST",f"/api/messages/{mid}/finish",{"claim_key":"claim-0001","state":"done","reply":"test"})[0],409)
        self.assertEqual(self.send("x"*4001,"request-0002")[0],400)
        self.assertEqual(self.call("mio","GET","/api/messages?limit=999")[0],400)

if __name__=="__main__":unittest.main()
