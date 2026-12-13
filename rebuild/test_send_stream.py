import io,json,os,tempfile,threading,unittest
from unittest.mock import patch
from rebuild import ace
from rebuild.chat import Chat,make_app
from rebuild.model_config import KeyProvider
from rebuild.test_live_reasoning import GatedResponse
from rebuild.test_ace_dispatch import tid

class SendStreamTests(unittest.TestCase):
    def fixture(self,broken=False,guest=False):
        root=tempfile.TemporaryDirectory();self.addCleanup(root.cleanup)
        first,release=threading.Event(),threading.Event();self.addCleanup(release.set)
        requests=[]
        class Opener:
            def open(self,req,timeout):
                requests.append(json.loads(req.data))
                return GatedResponse(first,release,broken)
        ds=KeyProvider("DeepSeek","https://api.deepseek.com/chat/completions","fixture","fixture-only","enabled")
        chat=Chat(root.name,[ds],independent_environment=True)
        sid=chat.create("owner");turn=tid()
        ace.save_settings(chat.store,"owner","manual","A",False)
        app=make_app(chat,lambda e:None,"https://example.test",verified_principal=lambda e:e.get("principal"))
        raw=json.dumps({"session":sid,"id":turn,"provider":"DeepSeek","thinking":"enabled","text":"hello"}).encode()
        env={"REQUEST_METHOD":"POST","PATH_INFO":"/api/send","HTTP_ORIGIN":"https://example.test",
             "CONTENT_TYPE":"application/json","CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw),
             "HTTP_ACCEPT":"application/x-ndjson","principal":("owner",not guest)}
        return chat,sid,turn,app,env,first,release,requests,Opener()

    def run_case(self,broken=False,guest=False):
        chat,sid,turn,app,env,first,release,requests,opener=self.fixture(broken,guest)
        with patch.dict(os.environ,{"SYNORA_DIALOGUE_TYPES":"off"}),patch("synora.runtime.build_opener",return_value=opener):
            headers=[]
            stream=app(env,lambda s,h:headers.append((s,dict(h))))
            try:
                self.assertEqual(headers[0][1]["Content-Type"],"application/x-ndjson; charset=utf-8")
                self.assertEqual(json.loads(next(stream))["type"],"ready")
                self.assertTrue(first.wait(10))
                msg=json.loads(next(stream))
                self.assertEqual(msg,{"type":"reasoning","slot":"rebuild-chat","reset":True,"text":"synthetic first"})
                self.assertFalse(release.is_set())
                self.assertEqual(len(requests),1)
                if guest:
                    for path,principal,code in [(f"/api/progress/{sid}/{turn}",("owner",False),"200"),(f"/api/progress/{sid}/{turn}",("other",False),"404"),(f"/api/observe/{sid}/{turn}",("owner",False),"403")]:
                        status=[]
                        value=json.loads(b"".join(app({"REQUEST_METHOD":"GET","PATH_INFO":path,"principal":principal},lambda s,h:status.append(s))))
                        self.assertTrue(status[0].startswith(code))
                        if code=="200":
                            self.assertEqual(value["live_reasoning"]["text"],"synthetic first")
                            self.assertNotIn("stages",value)
                        else:self.assertNotIn("live_reasoning",value)
            finally:release.set()
            frames=[json.loads(x) for x in stream]
            self.assertEqual(frames[-1]["type"],"result")
            self.assertEqual(frames[-1]["result"]["state"],"uncertain" if broken else "done")
            if not broken:
                self.assertIn(" second","".join(f.get("text","") for f in frames))
                self.assertEqual(frames[-1]["result"]["answer"],"答复")
                if guest:
                    for principal,code in [(("owner",False),"200"),(("other",False),"404")]:
                        status=[]
                        value=json.loads(b"".join(app({"REQUEST_METHOD":"GET","PATH_INFO":"/api/history/"+sid,"principal":principal},lambda s,h:status.append(s))))
                        self.assertTrue(status[0].startswith(code))
                        if code=="200":self.assertEqual(value[0]["reasoning_content"],"synthetic first second")
                        else:self.assertNotIn("reasoning_content",value)
            self.assertEqual(len(requests),1)

    def test_immediate_before_completion(self):self.run_case()
    def test_broken_no_resend(self):self.run_case(True)
    def test_guest_own_stream_and_history(self):self.run_case(guest=True)

    def test_guest_and_invalid_origin_cannot_get_private_stream(self):
        chat,sid,turn,app,env,first,release,requests,opener=self.fixture()
        for principal,origin,code in [(None,"https://example.test","401"),(("owner",True),"https://other.test","403"),(("friend",False),"https://example.test","404")]:
            e={**env,"principal":principal,"HTTP_ORIGIN":origin,"wsgi.input":io.BytesIO(env["wsgi.input"].getvalue())}
            headers=[]
            data=b"".join(app(e,lambda s,h:headers.append((s,dict(h)))))
            self.assertTrue(headers[0][0].startswith(code))
            self.assertIn("application/json",headers[0][1]["Content-Type"])
            self.assertNotIn(b"reasoning",data)
        self.assertEqual(requests,[])

if __name__=="__main__":unittest.main()
