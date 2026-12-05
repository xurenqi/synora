"""Offline parameter import tests. All providers are in-process test doubles."""
import io
import json
import tempfile
import unittest
import uuid
from rebuild import ace
from rebuild.chat import Chat, make_app
from rebuild.test_ace_dispatch import Recorder

class ImportTests(unittest.TestCase):
    def setUp(self):
        self.root=tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.chat=Chat(self.root.name,[Recorder("DeepSeek",["好。"]*40,[])])
        self.store=self.chat.store
        self.owner="owner-a"
        self.session=self.chat.create(self.owner)
        self.package={"schema":"synora.aco.policy.v1","feature_id":ace.FEATURE_ID,
                      "dimension":1024,"routes":{"A":{"revision":0,"steps":["dialogue"]},
                      "B":{"revision":0,"steps":["cognition","dialogue"]}},
                      "parameters":{k:[0.0]*1025 for k in ("A","B")},
                      "metrics":{"samples":10000,"holdout":1000,"agreement":.99}}

    def test_import_predict_and_switch(self):
        self.package["parameters"]["A"][-1]=2.0
        first=ace.import_policy(self.store,self.owner,self.package)
        self.assertFalse(first["adopted"])
        self.assertIsNone(ace.view(self.store,self.owner)["active_version"])
        ace.activate(self.store,self.owner,first["version"])
        self.package["parameters"]["B"][-1]=4.0
        second=ace.import_policy(self.store,self.owner,self.package)
        self.assertEqual(ace.view(self.store,self.owner)["active_version"],first["version"])
        ace.activate(self.store,self.owner,second["version"])
        turn=uuid.uuid4().hex
        self.chat.send(self.owner,self.session,turn,"DeepSeek","测试导入")
        view=ace.view(self.store,self.owner)
        self.assertEqual(view["predictions"][0]["version"],second["version"])
        self.assertGreater(view["predictions"][0]["scores"]["B"],view["predictions"][0]["scores"]["A"])
        self.assertEqual(view["versions"][0]["samples"],0)
        self.assertEqual(view["versions"][0]["reported_metrics"]["agreement"],.99)
        ace.activate(self.store,self.owner,first["version"])
        self.assertEqual(ace.view(self.store,self.owner)["active_version"],first["version"])
        self.assertEqual(ace.view(self.store,"owner-b")["versions"],[])
        with self.assertRaises(KeyError): ace.activate(self.store,"owner-b",first["version"])

    def test_invalid_import_does_not_replace_active(self):
        first=ace.import_policy(self.store,self.owner,self.package)
        ace.activate(self.store,self.owner,first["version"])
        for invalid in [
            {**self.package,"dimension":256},
            {**self.package,"feature_id":"other"},
            {**self.package,"parameters":{"A":[float("nan")]*1025,"B":[0]*1025}},
            {**self.package,"parameters":{"A":[0]*1024,"B":[0]*1025}},
            {**self.package,"routes":{**self.package["routes"],"B":{"revision":1,"steps":["cognition","dialogue"]}}}
        ]:
            with self.assertRaises(ValueError): ace.import_policy(self.store,self.owner,invalid)
        v=ace.view(self.store,self.owner)
        self.assertEqual(v["active_version"],first["version"])
        self.assertEqual(len(v["versions"]),1)

    def test_evaluation_uses_local_labels_not_reported_metrics(self):
        self.package["parameters"]["A"][-1]=2.0
        version=ace.import_policy(self.store,self.owner,self.package)["version"]
        with self.assertRaises(ValueError): ace.evaluate_import(self.store,self.owner,version)
        for i in range(4):
            turn=uuid.uuid4().hex
            self.chat.send(self.owner,self.session,turn,"DeepSeek","测试"+str(i))
            ace.correct(self.store,self.owner,turn,"A" if i%2==0 else "B",0)
        result=ace.evaluate_import(self.store,self.owner,version)
        self.assertEqual(result["samples"],4)
        self.assertEqual(result["agreement"],.5)
        self.assertEqual(ace.view(self.store,self.owner)["versions"][0]["reported_metrics"]["agreement"],.99)

    def test_web_import_boundary(self):
        def request(path,body,identity="owner-a",origin="https://example.test"):
            app=make_app(self.chat,lambda env:identity,"https://example.test")
            data=json.dumps(body).encode()
            status=[]
            response=b"".join(app({"PATH_INFO":path,"REQUEST_METHOD":"POST",
                "CONTENT_TYPE":"application/json","CONTENT_LENGTH":str(len(data)),
                "HTTP_ORIGIN":origin,"wsgi.input":io.BytesIO(data)},lambda s,h:status.append(s)))
            return status[0],json.loads(response)
        self.assertTrue(request("/api/ace/import",self.package,identity=None)[0].startswith("401"))
        self.assertTrue(request("/api/ace/import",self.package,origin="https://other.test")[0].startswith("403"))
        status,result=request("/api/ace/import",self.package)
        self.assertTrue(status.startswith("200"))
        self.assertFalse(result["adopted"])
        self.assertTrue(request("/api/ace/activate",{"version":result["version"]})[0].startswith("200"))
