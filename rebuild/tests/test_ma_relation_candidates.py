"""New synthetic short-dialogue contract tests; no real user data."""
import sqlite3
import unittest
from unittest.mock import patch
from rebuild import ma_advisor, ma_history_sync
from rebuild.ma_runtime import relation_candidates as graph


class RelationCandidatesTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        CREATE TABLE rebuild_sessions(id TEXT PRIMARY KEY,owner TEXT);
        CREATE TABLE rebuild_session_options(session TEXT,deleted_at REAL);
        CREATE TABLE rebuild_turns(id TEXT PRIMARY KEY,session TEXT,prompt TEXT,
            answer TEXT,created REAL,event INTEGER,state TEXT);
        INSERT INTO rebuild_sessions VALUES('a','alice'),('b','bob');
        """)
        for ref,session,body in (
            ("a1","a","我喜欢青梨"),("a2","a","青梨属于水果"),
            ("a3","a","我拥有收音机"),("a4","a","收音机属于电器"),
            ("b1","b","我喜欢山竹"),("b2","b","山竹属于水果"),
            ("a5","a","假设我喜欢木瓜"),("a6","a","我可能喜欢橙子"),
            ("a7","a","我喜欢柚子吗？"),
        ):
            self.add(ref,session,body)
        self.refresh("alice")
        self.refresh("bob")

    def tearDown(self):
        self.db.close()

    def add(self,ref,session,body,answer="我喜欢芒果"):
        self.db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?)",
                        (ref,session,body,answer,10,1,"done"))

    def rows(self,owner):
        return ma_advisor.history(self.db,owner,"",before=20)

    def refresh(self,owner):
        return graph.sync(self.db,owner,self.rows(owner))

    def read(self,subject="我",predicate="likes",**kwargs):
        return graph.bundle(self.db,"alice",subject,predicate,**kwargs)

    def refs(self,result):
        return {e["ref"] for e in result["evidence"]}

    def test_prebuilt_path(self):
        r=self.read(second="category")
        self.assertEqual(r["paths"],[["a1:user","a2:user"]])
        self.assertEqual(self.refs(r),{"a1:user","a2:user"})
        self.assertFalse(r["sufficient"] or r["identity_verified"] or r["query_plan_verified"])
        self.assertEqual(r["evidence"][0]["quote"],"我喜欢青梨")

    def test_owner_scope(self):
        r=graph.bundle(self.db,"bob","我","likes",second="category")
        self.assertEqual(self.refs(r),{"b1:user","b2:user"})
        self.assertEqual(self.refs(self.read()),{"a1:user"})

    def test_ai_and_hypothetical_excluded(self):
        self.assertEqual(self.refresh("alice"),4)
        self.assertEqual(self.refs(self.read()),{"a1:user"})

    def test_idempotent(self):
        a=list(map(tuple,self.db.execute("SELECT * FROM "+graph.TABLE+" ORDER BY owner,ref")))
        self.refresh("alice")
        self.assertEqual(a,list(map(tuple,self.db.execute("SELECT * FROM "+graph.TABLE+" ORDER BY owner,ref"))))

    def test_source_edit_before_sync(self):
        self.db.execute("UPDATE rebuild_turns SET prompt='我喜欢李子' WHERE id='a1'")
        self.assertEqual(self.refs(self.read()),set())
        self.refresh("alice")
        self.assertEqual(self.read()["evidence"][0]["object"],"李子")

    def test_session_deletion_before_sync(self):
        self.db.execute("INSERT INTO rebuild_session_options VALUES('a',11)")
        self.assertEqual(self.refs(self.read()),set())
        self.assertEqual(self.refresh("alice"),0)
        self.assertEqual(self.refresh("bob"),2)

    def test_negative_not_a_positive_path(self):
        self.add("a8","a","我不喜欢哈密瓜")
        self.add("a9","a","哈密瓜属于水果")
        self.refresh("alice")
        r=self.read(second="category",limit=4)
        self.assertIn("a8:user",self.refs(r))
        self.assertNotIn("a9:user",self.refs(r))

    def test_conflict_retained(self):
        self.add("a8","a","我不喜欢青梨")
        self.refresh("alice")
        r=self.read(second="category")
        self.assertEqual(r["state"],"candidate_conflict")
        self.assertEqual(self.refs(r),{"a1:user","a8:user"})
        self.assertFalse(r["paths"])

    def test_visibility_and_budget(self):
        r=graph.shadow_query(self.db,"alice","我喜欢的东西属于哪类？",
                             self.rows("alice"),["a2"],"current")
        self.assertEqual(r["path_count"],0)
        r=self.read(second="category",limit=1)
        self.assertEqual(len(r["evidence"]),1)
        self.assertFalse(r["paths"])

    def test_query_diagnostic(self):
        r=graph.shadow_query(self.db,"alice","我喜欢的东西属于哪类？",
                             self.rows("alice"),[],"current")
        self.assertEqual((r["evidence_count"],r["path_count"]),(2,1))
        self.assertNotIn("quote",r)
        self.assertNotIn("evidence",r)
        self.assertFalse(r["identity_verified"])

    def test_unsupported_query(self):
        r=graph.shadow_query(self.db,"alice","我以前喜欢什么？",
                             self.rows("alice"),[],"current")
        self.assertEqual(r["state"],"unsupported")

    def test_invalidation(self):
        ma_history_sync.invalidate(self.db,"alice")
        self.assertEqual(self.refs(self.read()),set())
        self.assertEqual(self.refresh("bob"),2)

    def test_refresh_opt_in_and_failure_local(self):
        graph.invalidate(self.db,"alice")
        with patch.object(ma_history_sync,"sync",return_value={"revision":1}):
            with patch.dict("os.environ",{"SYNORA_MA_EVIDENCE_MODE":""}):
                self.assertEqual(ma_history_sync.refresh(self.db,"alice",before=20),{"revision":1})
            with patch.dict("os.environ",{"SYNORA_MA_EVIDENCE_MODE":"shadow"}):
                self.assertEqual(ma_history_sync.refresh(self.db,"alice",before=20)["relation_candidates"],4)
                with patch.object(graph,"sync",side_effect=ValueError):
                    r=ma_history_sync.refresh(self.db,"alice",before=20)
                    self.assertTrue(r["relation_shadow_unavailable"])
                    self.assertEqual(r["revision"],1)


if __name__=="__main__":
    unittest.main()
