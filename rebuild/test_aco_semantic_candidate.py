import json
import math
import tempfile
import unittest
from unittest.mock import patch
from rebuild import ace,aco_semantic,aco_candidate
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import Recorder,tid

class SemanticPolicyTests(unittest.TestCase):
    def package(self,feature_id,dimension):
        return {"schema":"synora.aco.policy.v1","feature_id":feature_id,"dimension":dimension,
                "routes":{k:{"revision":0,"steps":v["steps"]} for k,v in ace.ROUTES.items()},
                "parameters":{k:[0.0]*dimension+[bias] for k,bias in (("A",.2),("B",.4),("C",-.3))}}

    def test_feature_dimensions_and_seed_split(self):
        v=aco_semantic.normalize([2.0]*256)
        self.assertEqual(len(v),256)
        self.assertAlmostEqual(sum(x*x for x in v.values()),1)
        for invalid in ([0.0]*256,[1.0]*255,[math.nan]*256):
            with self.assertRaises(ValueError): aco_semantic.normalize(invalid)
        train,holdout=aco_candidate.split("train"),aco_candidate.split("holdout")
        self.assertEqual(len(train),72);self.assertEqual(len(holdout),24)
        self.assertFalse(set(t for t,_ in train)&set(t for t,_ in holdout))
        for k in ("A","B","C"):
            self.assertEqual(sum(y==k for _,y in train),24)
            self.assertEqual(sum(y==k for _,y in holdout),8)
        w=ace.fit([({0:1.0},"B")],["A","B","C"],dimension=256)
        self.assertEqual(len(w["B"]),257)
        self.assertGreater(ace.scores(w,{0:1})["B"],ace.scores(w,{0:1})["A"])

    def test_new_family_is_versioned_and_learns_once(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[Recorder("DeepSeek",["回复"],[])],independent_environment=True)
            owner="a";session=chat.create(owner)
            old=self.package(ace.FEATURE_ID,ace.DIM)
            new=self.package(aco_semantic.FEATURE_ID,aco_semantic.DIM)
            ace.import_policy(chat.store,owner,old);ace.activate(chat.store,owner,1)
            self.assertEqual(ace.import_policy(chat.store,owner,new)["version"],2)
            self.assertEqual(ace.view(chat.store,owner)["active_version"],1)
            with patch.object(aco_semantic,"features",side_effect=RuntimeError("not installed")):
                with self.assertRaises(RuntimeError): ace.activate(chat.store,owner,2)
            self.assertEqual(ace.view(chat.store,owner)["active_version"],1)
            with patch.object(aco_semantic,"features",return_value={0:1.0}):
                ace.activate(chat.store,owner,2)
                ace.save_settings(chat.store,owner,"manual","A",False)
                turn=tid();chat.send(owner,session,turn,"DeepSeek","回忆历史")
                ace.correct(chat.store,owner,turn,"B",0)
                ace.save_settings(chat.store,owner,"manual","A",True)
                report=ace.maybe_train(chat.store,owner)
                self.assertEqual((report["parent_version"],report["updates"],report["dimension"]),(2,1,256))
                self.assertEqual(ace.maybe_train(chat.store,owner)["updates"],0)
                with chat.store.transaction(write=False) as db:
                    rows=db.execute("SELECT version,parameters,metrics FROM rebuild_ace_models ORDER BY version").fetchall()
                    self.assertEqual(json.loads(rows[0]["parameters"]),old["parameters"])
                    self.assertEqual(json.loads(rows[1]["parameters"]),new["parameters"])
                    w=json.loads(rows[2]["parameters"])
                    self.assertGreater(ace.scores(w,{0:1.0})["B"],ace.scores(new["parameters"],{0:1.0})["B"])
                    self.assertEqual(json.loads(rows[2]["metrics"])["feature_id"],aco_semantic.FEATURE_ID)
            with patch.object(aco_semantic,"features",side_effect=RuntimeError("missing encoder")):
                with chat.store.transaction() as db:
                    p=ace.predict(db,owner,tid(),"当前测试")
                    self.assertEqual(p["version"],1)
            self.assertEqual(ace.view(chat.store,owner)["active_version"],3)

if __name__=="__main__": unittest.main()
