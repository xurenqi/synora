import json
import tempfile
import unittest
from rebuild.chat import Chat
from rebuild import ace
from rebuild.test_ace_dispatch import Recorder, tid

class IncrementalTests(unittest.TestCase):
    def test_top1_even_on_close_scores_and_stable_tie(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[],independent_environment=True)
            with chat.store.transaction() as db:
                for scores,expected in (({"A":.3462,"B":.6537,"C":.0001},"B"),
                    ({"A":.49,"B":.50,"C":.01},"B"),({"C":.4,"B":.4,"A":.2},"B")):
                    decision=ace.choose_dispatch(db,"a",tid(),{"scores":scores,"version":1},cognition_available=True)
                    self.assertEqual((decision["route"],decision["reason"]),(expected,"learned"))

    def test_increment_once_from_import_and_recover_on_correction(self):
        with tempfile.TemporaryDirectory() as root:
            log=[];ds=Recorder("DeepSeek",["答复"]*4,log)
            chat=Chat(root,[ds],independent_environment=True)
            owner="a";session=chat.create(owner)
            package={"schema":"synora.aco.policy.v1","feature_id":ace.FEATURE_ID,"dimension":ace.DIM,
                "routes":{k:{"revision":0,"steps":v["steps"]} for k,v in ace.ROUTES.items()},
                "parameters":{k:[0.0]*ace.DIM+[v] for k,v in (("A",.2),("B",.6),("C",-3.0))}}
            ace.import_policy(chat.store,owner,package);ace.activate(chat.store,owner,1)
            ace.save_settings(chat.store,owner,"manual","A",False)
            old=tid();chat.send(owner,session,old,ds.name,"旧教学")
            with chat.store.transaction() as db:
                db.execute("INSERT INTO rebuild_ace_labels VALUES(?,?,1,?,?,?,?,?)",(owner,old,"A",0,"teacher",None,1.0))
            turn=tid();prompt="以前有没有说你好"
            chat.send(owner,session,turn,ds.name,prompt)
            ace.correct(chat.store,owner,turn,"B",0)
            x=ace.features(prompt);p0=ace.scores(package["parameters"],x)["B"]
            ace.save_settings(chat.store,owner,"manual","A",True)
            v=ace.maybe_train(chat.store,owner);self.assertEqual((v["version"],v["updates"],v["parent_version"]),(2,1,1))
            self.assertEqual(v["learning_rate"],.01)
            with chat.store.transaction(write=False) as db:
                rows=db.execute("SELECT version,parameters,metrics FROM rebuild_ace_models ORDER BY version").fetchall()
                self.assertEqual(json.loads(rows[0]["parameters"]),package["parameters"])
                w=json.loads(rows[1]["parameters"]);p1=ace.scores(w,x)["B"]
                self.assertGreater(p1,p0);self.assertLess(p1-p0,.02)
                self.assertEqual(json.loads(rows[1]["metrics"])["sources"],[[turn,1]])
            self.assertEqual(ace.maybe_train(chat.store,owner)["updates"],0)
            self.assertEqual(len(ace.view(chat.store,owner)["versions"]),2)
            ace.correct(chat.store,owner,turn,"A",1)
            v=ace.maybe_train(chat.store,owner)
            self.assertEqual((v["version"],v["parent_version"],v["updates"]),(3,1,1))
            with chat.store.transaction(write=False) as db:
                row=db.execute("SELECT parameters,metrics FROM rebuild_ace_models WHERE version=3").fetchone()
                self.assertLess(ace.scores(json.loads(row["parameters"]),x)["B"],p0)
                self.assertEqual(json.loads(row["metrics"])["sources"],[[turn,2]])
            self.assertEqual(log,["DeepSeek","DeepSeek"])

    def test_teacher_sees_each_historical_window_not_current_memory(self):
        with tempfile.TemporaryDirectory() as root:
            log=[];ds=Recorder("DeepSeek",["答复"]*31,log)
            q=Recorder("Qwen",['{"note":"复盘","chat_context":"","ace_routes":[{"ref":"5","route":"A"},{"ref":"6","route":"B"}]}'],log)
            chat=Chat(root,[ds,q],independent_environment=True)
            owner="a";session=chat.create(owner);ace.save_settings(chat.store,owner,"manual","A",False)
            chat.layers.write(owner,"L1","旧背景",0)
            ids=[]
            for i in range(31):
                if i==30: chat.layers.write(owner,"L1","新背景",1)
                turn=tid();ids.append(turn)
                chat.send(owner,session,turn,ds.name,"原始问候" if i==0 else ("以前问候过吗" if i>=29 else "交流"+str(i)))
            chat.reflect(owner,session,ids[-1],"Qwen")
            data=json.loads(q.requests[0][-1]["content"])
            self.assertEqual(len(data["recent_dialogue"]),6)
            pool=data["context_pool"]
            before,after=data["recent_dialogue"][-2:]
            self.assertTrue(before["visible_context"]["complete"])
            self.assertTrue(after["visible_context"]["complete"])
            self.assertIn("h:"+ids[0],before["visible_context"]["history_refs"])
            self.assertNotIn("h:"+ids[0],after["visible_context"]["history_refs"])
            self.assertNotIn("h:"+ids[-1],after["visible_context"]["history_refs"])
            self.assertEqual(pool["h:"+ids[0]]["user"],"原始问候")
            self.assertEqual(pool[before["visible_context"]["background_ref"]]["L1"],"旧背景")
            self.assertEqual(pool[after["visible_context"]["background_ref"]]["L1"],"新背景")
            labels=ace.view(chat.store,owner)["samples"]
            self.assertEqual({x["turn"]:x["route"] for x in labels},{ids[-2]:"A",ids[-1]:"B"})
            self.assertTrue(all(x["origin"]=="teacher_context" for x in labels))
            self.assertEqual(log,["DeepSeek"]*31+["Qwen"])

    def test_preflight_sees_full_original_context_and_no_second_selection_call(self):
        with tempfile.TemporaryDirectory() as root:
            log=[];ds=Recorder("DeepSeek",["答复"]*5,log)
            q=Recorder("Qwen",['{"context":"已知","need":"","ace_route":"A"}'],log)
            chat=Chat(root,[ds,q],independent_environment=True)
            owner="a";session=chat.create(owner);ace.save_settings(chat.store,owner,"manual","A",False)
            for i in range(4): chat.send(owner,session,tid(),ds.name,"先前内容"+str(i))
            ace.save_settings(chat.store,owner,"manual","B",False)
            turn=tid();chat.send(owner,session,turn,ds.name,"之前说过什么")
            data=json.loads(q.requests[0][-1]["content"])
            self.assertTrue(any(m["content"]=="先前内容0" for m in data["recent_context"]))
            self.assertEqual(data["recent_context"],ds.requests[-1][:-2])
            self.assertEqual(log,["DeepSeek"]*4+["Qwen","DeepSeek"])
            self.assertEqual(ace.view(chat.store,owner)["samples"][0]["origin"],"teacher_context")

if __name__=="__main__":
    unittest.main()
