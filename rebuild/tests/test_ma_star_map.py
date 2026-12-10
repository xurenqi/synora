"""Run with python -m unittest discover -s rebuild/tests -p test_ma_star_map.py."""
import json
import math
import sqlite3
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch
from rebuild import ma_star_map, ma_persistent, ma_advisor, ma_history_sync
from rebuild.chat import make_app

NOW=86400*100

class StarMapTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
            CREATE TABLE rebuild_sessions(id TEXT, owner TEXT);
            CREATE TABLE rebuild_turns(id TEXT,session TEXT,prompt TEXT,answer TEXT,created REAL,event INT,state TEXT);
            CREATE TABLE rebuild_session_options(session TEXT,deleted_at REAL);
            INSERT INTO rebuild_sessions VALUES('a','owner-a'),('b','owner-b');
        """)
        self.db.executemany("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?)",[
            ("a1","a","orange","fruit",NOW-86400*2,1,"done"),
            ("a2","a","winter","garden",NOW-86400,2,"done"),
            ("b1","b","guitar","music",NOW-86400*2,3,"done"),
        ])
        ma_history_sync.init(self.db)
        for owner in ("owner-a","owner-b"):
            rows=ma_history_sync.safe_events(ma_advisor.history(self.db,owner,"",before=NOW))
            state=ma_persistent.invoke("sync",None,events=rows)["state"]
            body=ma_persistent.encode(state)
            self.db.execute("INSERT INTO rebuild_ma_index VALUES(?,?,?,?)",
                            (owner,1,body,ma_persistent.digest(body)))
        self.db.commit()
    def tearDown(self):
        self.db.close()
    def get(self,owner="owner-a"):
        return ma_star_map.view(self.db,owner,now=NOW)
    def test_real_engine_weights(self):
        g=self.get()
        self.assertEqual(g["status"],"ready")
        labels={n["id"]:n["label"] for n in g["nodes"]}
        links={(labels[e["source"]],labels[e["target"]]):e for e in g["edges"]}
        self.assertIn(("orange","fruit"),links)
        self.assertNotIn(("fruit","orange"),links)
        d=2**(-2/30)
        self.assertAlmostEqual(links["orange","fruit"]["raw_weight"],.7*d/(d+2))
        self.assertAlmostEqual(links["orange","fruit"]["weight"],d/(d+2))
        self.assertEqual(g["activation"],[])
        self.assertNotIn("rows",g)
        self.assertNotIn("owner",g)
    def test_owner_isolation(self):
        self.assertNotIn("guitar",{n["label"] for n in self.get()["nodes"]})
        self.assertNotIn("orange",{n["label"] for n in self.get("owner-b")["nodes"]})
        self.assertEqual(self.get("unknown")["status"],"not_indexed")
    def test_changed_source(self):
        self.db.execute("UPDATE rebuild_turns SET prompt='changed' WHERE id='a1'")
        self.assertEqual(self.get()["status"],"stale_index")
        self.assertEqual(self.get()["nodes"],[])
    def test_deleted_session(self):
        self.db.execute("INSERT INTO rebuild_session_options VALUES('a',?)",(NOW,))
        self.assertEqual(self.get()["status"],"stale_index")
        self.assertEqual(self.get()["nodes"],[])
    def test_checksum(self):
        self.db.execute("UPDATE rebuild_ma_index SET sha256='bad' WHERE owner='owner-a'")
        self.assertEqual(self.get()["status"],"invalid_index")
    def test_read_only(self):
        self.db.execute("PRAGMA query_only=ON")
        before=self.db.total_changes
        self.assertEqual(self.get()["status"],"ready")
        self.assertEqual(self.db.total_changes,before)
    def test_bounds(self):
        state=json.loads(self.db.execute("SELECT snapshot FROM rebuild_ma_index WHERE owner='owner-a'").fetchone()[0])
        g=ma_star_map.project(state,NOW/86400,max_nodes=2,max_edges=1)
        self.assertLessEqual(len(g["nodes"]),2)
        self.assertLessEqual(len(g["edges"]),1)
        self.assertTrue(all(0<=e["weight"]<=1 for e in g["edges"]))
    def test_auth_route(self):
        @contextmanager
        def transaction(write=True):
            self.assertFalse(write)
            yield self.db
        chat=SimpleNamespace(store=SimpleNamespace(transaction=transaction))
        def request(principal,query=""):
            app=make_app(chat,lambda env:None,"https://example.test",verified_principal=lambda env:principal)
            statuses=[]
            body=b"".join(app({"PATH_INFO":"/api/ma/star-map","REQUEST_METHOD":"GET","QUERY_STRING":query},
                              lambda status,headers:statuses.append((status,dict(headers)))))
            return statuses[0],json.loads(body)
        self.assertEqual(request(None)[0][0],"401 Unauthorized")
        self.assertEqual(request(("owner-a",False))[0][0],"403 Forbidden")
        with patch.object(ma_star_map.time,"time",return_value=NOW):
            status,g=request(("owner-a",True),"owner=owner-b")
        self.assertEqual(g["status"],"ready")
        self.assertIn("orange",{n["label"] for n in g["nodes"]})
        self.assertEqual(status[0],"200 OK")
        self.assertEqual(status[1]["Cache-Control"],"no-store")
        self.assertNotIn("guitar",{n["label"] for n in g["nodes"]})

class SemanticMapTests(unittest.TestCase):
    def setUp(self):
        StarMapTests.setUp(self)
        from rebuild.ma_runtime import relation_candidates as rc
        self.db.execute("UPDATE rebuild_turns SET prompt='我喜欢橘子' WHERE id='a1'")
        self.db.execute("UPDATE rebuild_turns SET prompt='橘子属于水果' WHERE id='a2'")
        self.db.execute("UPDATE rebuild_turns SET prompt='我拥有钢琴' WHERE id='b1'")
        self.db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?)",
                        ("a3","a","我不喜欢橘子","知道了",NOW-10,4,"done"))
        self.db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?)",
                        ("a4","a","假设我拥有跑车","知道了",NOW-8,5,"done"))
        for owner in ("owner-a","owner-b"):
            rc.sync(self.db,owner,ma_advisor.history(self.db,owner,"",before=NOW))
        self.db.commit()
    tearDown=StarMapTests.tearDown
    def semantic(self,owner="owner-a"):
        return ma_star_map.semantic_view(self.db,owner,now=NOW)
    def test_semantic_projection(self):
        g=self.semantic()
        self.assertEqual(g["status"],"ready")
        labels={n["id"]:n["label"] for n in g["nodes"]}
        self.assertEqual(set(labels.values()),{"我","橘子","水果"})
        self.assertEqual(len(g["edges"]),3)
        self.assertEqual(g["weight_kind"],"source_count")
        self.assertTrue(all(e["raw_weight"] is None for e in g["edges"]))
        self.assertEqual(sum(e["conflict"] for e in g["edges"]),2)
        self.assertEqual(g["activation"],[])
        self.assertFalse(g["identity_verified"])
    def test_semantic_changed_deleted(self):
        self.db.execute("UPDATE rebuild_turns SET prompt='changed' WHERE id='a2'")
        self.assertNotIn("水果",{n["label"] for n in self.semantic()["nodes"]})
        self.db.execute("INSERT INTO rebuild_session_options VALUES('a',?)",(NOW,))
        self.assertEqual(self.semantic()["nodes"],[])
    def test_semantic_owner(self):
        self.assertEqual({n["label"] for n in self.semantic("owner-b")["nodes"]},{"我","钢琴"})
        self.assertEqual(self.semantic("unknown")["nodes"],[])
    def test_semantic_read_only(self):
        self.db.execute("PRAGMA query_only=ON")
        before=self.db.total_changes
        self.assertEqual(self.semantic()["status"],"ready")
        self.assertEqual(self.db.total_changes,before)

if __name__=="__main__":
    unittest.main()
