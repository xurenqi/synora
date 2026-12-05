"""Isolated version lifecycle and owner/auth regression tests."""
import io, json, tempfile, unittest
from rebuild import ace
from rebuild.chat import Chat, make_app

class AcoVersionManagement(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.chat=Chat(self.tmp.name, [])
        self.app=make_app(self.chat,lambda env:env.get("test.owner"),"https://test.invalid")
        self.package={"schema":"synora.aco.policy.v1","feature_id":ace.FEATURE_ID,"dimension":ace.DIM,
            "routes":{k:{"revision":0,"steps":v["steps"]} for k,v in ace.ROUTES.items()},
            "parameters":{k:[0.0]*(ace.DIM+1) for k in ace.ROUTES},
            "metrics":{"samples":19535,"holdout":4891,"agreement":0.8094}}
    def call(self,path,body=None,owner="owner",origin="https://test.invalid"):
        raw=json.dumps(body).encode() if body is not None else b""
        env={"PATH_INFO":"/api/ace"+path,"REQUEST_METHOD":"POST" if body is not None else "GET",
             "CONTENT_TYPE":"application/json","CONTENT_LENGTH":str(len(raw)),
             "HTTP_ORIGIN":origin,"wsgi.input":io.BytesIO(raw),"test.owner":owner}
        status=[]
        result=self.app(env,lambda s,h:status.append(int(s.split()[0])))
        return status[0],json.loads(b"".join(result))
    def ok(self,path,body=None,owner="owner"):
        status,result=self.call(path,body,owner)
        self.assertEqual(status,200,result)
        return result
    def test_lifecycle(self):
        self.assertEqual(self.ok("/import",self.package)["version"],1)
        self.assertEqual(self.ok("/import",self.package)["version"],2)
        self.assertIsNone(self.ok("")["active_version"])
        self.ok("/activate",{"version":1})
        self.assertEqual(self.call("/delete",{"version":1})[0],409)
        self.assertEqual(self.call("/deactivate",{"version":2})[0],409)
        self.ok("/deactivate",{"version":1})
        self.assertIsNone(self.ok("")["active_version"])
        self.ok("/activate",{"version":2})
        self.ok("/delete",{"version":1})
        self.ok("/delete",{"version":1})
        view=self.ok("")
        self.assertEqual(view["active_version"],2)
        self.assertEqual([v["version"] for v in view["versions"]],[2])
        self.assertEqual(self.call("/activate",{"version":1})[0],404)
        self.assertEqual(self.call("/evaluate-import",{"version":1})[0],404)
        self.assertEqual(self.ok("/import",self.package)["version"],3)
        with self.chat.store.transaction(write=False) as db:
            row=db.execute("SELECT parameters,metrics FROM rebuild_ace_models WHERE owner=? AND version=1",("owner",)).fetchone()
            self.assertEqual(row["parameters"],"{}")
            self.assertIn("deleted_at",json.loads(row["metrics"]))
    def test_access_and_independence(self):
        self.ok("/import",self.package)
        self.ok("/activate",{"version":1})
        self.assertEqual(self.call("/delete",{"version":1},owner=None)[0],401)
        self.assertEqual(self.call("/delete",{"version":1},origin="https://else.invalid")[0],403)
        self.assertEqual(self.call("/delete",{"version":1},owner="other")[0],404)
        self.ok("/import",self.package,owner="other")
        self.ok("/delete",{"version":1},owner="other")
        self.assertEqual(self.ok("")["active_version"],1)
        self.assertEqual(len(self.ok("")["versions"]),1)
        self.assertEqual(self.ok("",owner="other")["versions"],[])
        self.assertEqual(self.call("/delete",{"version":True})[0],400)

if __name__=="__main__":
    unittest.main()
