"""Synthetic acceptance of scoped graph storage and actual BGE prelinking."""
import tempfile,unittest
from pathlib import Path
from graph import Graph
from semantic import SemanticIndex

def ann(body,nature="real",concepts=(),facts=()):
    return dict(start=0,end=len(body),nature=nature,concepts=list(concepts),facts=list(facts))
def fact(body,subj,pred,obj,**kw):
    return dict(start=0,end=len(body),subject=subj,predicate=pred,object=obj,asserted=True,**kw)

class Storage(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"g.db";self.g=Graph(self.path)
    def tearDown(self):self.g.close();self.tmp.cleanup()
    def put(self,doc,body,nature="real",concepts=(),facts=(),owner="alice"):
        return self.g.ingest(owner,doc,body,[ann(body,nature,concepts,facts)])
    def test_immutable(self):
        self.assertTrue(self.put("x","我喜欢橘子"));self.assertFalse(self.put("x","我喜欢橘子"))
        with self.assertRaises(ValueError):self.put("x","另一个内容")
    def test_default_unknown(self):
        self.g.ingest("alice","u","我是医生。")
        self.assertEqual(self.g.facts("alice"),[])
        self.assertEqual({r[0] for r in self.g.db.execute("SELECT world FROM nodes")},{"unknown:u"})
    def test_fiction(self):
        t="我是医生。";self.put("story",t,"fiction",["我"],[fact(t,"我","职业","医生")])
        self.assertEqual(self.g.facts("alice"),[])
        self.assertEqual(self.g.facts("alice","fiction:story")[0]["object"],"医生")
    def test_mixed_long(self):
        a="现实中，我喜欢橘子。";b="虚构故事：我是星际医生。\n"+"这一天他仰望星空。"*400
        self.g.ingest("alice","essay",a+b,[ann(a,"real",["橘子"],[fact(a,"我","喜欢","橘子")]),dict(start=len(a),end=len(a+b),nature="fiction",concepts=["星空"])])
        self.assertEqual(self.g.db.execute("SELECT body FROM documents").fetchone()[0],a+b)
        rows=list(self.g.db.execute("SELECT * FROM nodes WHERE doc='essay'"))
        self.assertTrue(all(r["label"]==(a+b)[r["lo"]:r["hi"]] for r in rows))
        self.assertTrue(all(len(r["label"])<=256 for r in rows if r["kind"]=="chunk"))
        self.assertEqual(len(self.g.facts("alice")),1)
        self.assertFalse(any("星际" in r["label"] for r in self.g.activate("alice","real",["橘子"],hops=5)))
    def test_unknown_gap(self):
        self.g.ingest("alice","gap","前面后面", [dict(start=2,end=4,nature="real")])
        self.assertEqual({r[0] for r in self.g.db.execute("SELECT world FROM nodes")},{"unknown:gap","real"})
    def test_quote_reject_fact(self):
        t="朋友说我是医生"
        with self.assertRaises(ValueError):self.put("quote",t,"quote",facts=[fact(t,"我","职业","医生")])
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM documents").fetchone()[0],0)
    def test_invalid_offsets_atomic(self):
        with self.assertRaises(ValueError):self.g.ingest("alice","bad","abc",[dict(start=0,end=4,nature="real")])
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM documents").fetchone()[0],0)
    def test_unasserted_reject(self):
        t="可能喜欢橘子";f=fact(t,"我","喜欢","橘子");f["asserted"]=False
        with self.assertRaises(ValueError):self.put("x",t,facts=[f])
    def test_time(self):
        a="以前喜欢橘子";b="现在不喜欢橘子"
        self.put("old",a,facts=[fact(a,"我","喜欢","橘子",valid_from="2020-01-01",valid_to="2025-01-01")])
        self.put("new",b,facts=[fact(b,"我","喜欢","橘子",polarity=-1,valid_from="2025-01-01")])
        self.assertEqual([f["polarity"] for f in self.g.facts("alice",at="2024-01-01")],[1])
        self.assertEqual([f["polarity"] for f in self.g.facts("alice",at="2025-01-01")],[-1])
        self.assertEqual(len(self.g.facts("alice")),2)
    def test_owner(self):
        t="我喜欢苹果"
        self.put("x",t,concepts=["苹果"],facts=[fact(t,"我","喜欢","苹果")],owner="bob")
        self.assertEqual(self.g.facts("alice"),[])
        self.assertEqual(self.g.activate("alice","real",["苹果"]),[])
    def test_reopen(self):
        self.put("x","冬天爱吃橘子",concepts=["橘子","冬天"])
        self.g.close();self.g=Graph(self.path)
        self.assertTrue(any(r["label"]=="冬天爱吃橘子" for r in self.g.activate("alice","real",["橘子"])))
    def test_association_not_truth(self):
        self.put("x","橘子和冬天",concepts=["橘子","冬天"])
        self.assertEqual(self.g.facts("alice"),[])

def bge_demo():
    from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
    with tempfile.TemporaryDirectory() as t:
        g=Graph(Path(t)/"graph.db")
        texts=["我平常喜欢吃橘子。","柑橘类水果包括橙子和橘子。","最近开始学习电路设计。","冬天经常买橘子吃。","我喜欢喝茶。"]
        for i,x in enumerate(texts):g.ingest("alice",str(i),x,[ann(x,"real",["橘子"] if i in (0,1,3) else [])])
        f="我是医生，喜欢吃橘子。";g.ingest("alice","novel",f,[ann(f,"fiction",["橘子"],[fact(f,"我","职业","医生")])])
        enc=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a")
        si=SemanticIndex(g,enc,"bge-35bd35a");a=si.build("alice","real");assert a["vectors_added"]==5
        assert si.build("alice","real")=={"vectors_added":0,"directed_edges_added":0}
        assert si.build("alice","fiction:novel")["vectors_added"]==1
        rows=si.retrieve("alice","real","我喜欢什么水果？",k=1,hops=3)
        assert rows and all(r["world"]=="real" and r["doc"]!="novel" for r in rows)
        assert not g.facts("alice")
        print("BGE build",a,"retrieval",[(r["doc"],r["label"],round(r["activation"],3),r["seed"]) for r in rows])
        print("BGE linked edges",g.db.execute("SELECT count(*) FROM edges WHERE kind LIKE 'semantic:%'").fetchone()[0])
        g.close()
if __name__=="__main__":
    r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Storage))
    if not r.wasSuccessful():raise SystemExit(1)
    bge_demo()
