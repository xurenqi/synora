"""New integration tests only; reuse already tested Graph/SemanticIndex."""
import tempfile,unittest
from pathlib import Path
from graph import Graph
from semantic import SemanticIndex
from ingest import Pipeline,classify

class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.g=Graph(Path(self.tmp.name)/"g.db")
        self.idx=StubIndex()
        self.p=Pipeline(self.g,self.idx)
    def tearDown(self):self.g.close();self.tmp.cleanup()
    def check(self,body,nature,**kw):
        r=self.p.ingest("alice","doc",body,**kw)
        self.assertEqual({s["nature"] for s in r["spans"]},{nature})
        self.assertEqual(self.g.facts("alice"),[])
        self.assertEqual(r["state"],"ready")
        return r
    def test_unknown_essay(self):
        self.check("我在海上醒来。\n"+"远处的岛屿消失在雾里。\n"*300,"unknown")
    def test_fiction_heading(self):
        self.check("小说：\n我喜欢橘子。\n【现实】\n我住在北京。","fiction")
        self.assertEqual(self.p.proposals("alice","doc"),[])
    def test_quoted_marker(self):
        self.check("朋友说：『小说：我住在北京。』","unknown")
    def test_hypothetical(self):
        self.check("假设：\n我住在北京。","hypothesis")
    def test_quote(self):
        self.check("引用：\n我喜欢橘子。","quote")
    def test_speculation(self):
        self.check("推测：\n我住在北京。","speculation")
    def test_first_person(self):
        r=self.check("我喜欢橘子。","real")
        self.assertEqual(r["candidates"],1)
        self.assertEqual(self.p.proposals("alice","doc")[0]["object"],"橘子")
    def test_negation(self):
        self.check("我不喜欢苹果。","real")
        self.assertEqual(self.p.proposals("alice","doc")[0]["polarity"],-1)
    def test_uncertain(self):
        self.check("我可能喜欢橘子。","unknown")
    def test_assistant(self):
        self.check("我喜欢橘子。","unknown",role="assistant")
    def test_import(self):
        self.check("我喜欢橘子。","unknown",role="import")
    def test_mixed(self):
        body="【现实】\n我喜欢橘子。\n【小说】\n我住在月球。\n【引用】\n我喜欢苹果。\n【现实】\n我住在上海。"
        r=self.p.ingest("alice","mixed",body,mode="mixed")
        self.assertEqual([s["nature"] for s in r["spans"]],["real","fiction","quote","real"])
        self.assertEqual("".join(body[s["start"]:s["end"]] for s in r["spans"]),body)
        self.assertEqual({x["object"] for x in self.p.proposals("alice","mixed")},{"橘子","上海"})
        self.assertEqual(self.g.facts("alice"),[])
        self.assertEqual(set(r["builds"]),{"real","fiction:mixed","quote:mixed"})
    def test_trusted_fiction_mode(self):
        self.check("我喜欢橘子。","fiction",mode="fiction")
    def test_retry_after_failure(self):
        self.idx.fail=True
        with self.assertRaises(RuntimeError):self.p.ingest("alice","x","我喜欢橘子。")
        self.assertEqual(self.g.db.execute("SELECT state FROM ingest_jobs").fetchone()[0],"pending")
        self.idx.fail=False
        r=self.p.ingest("alice","x","我喜欢橘子。")
        self.assertEqual(r["state"],"ready")
        self.assertEqual(len(self.p.proposals("alice","x")),1)
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM documents").fetchone()[0],1)
        with self.assertRaises(ValueError):self.p.ingest("alice","x","我不喜欢橘子。")
    def test_owner(self):
        self.p.ingest("alice","x","我喜欢橘子。")
        self.assertEqual(self.p.proposals("bob","x"),[])
    def test_unknown_reality_marker(self):
        self.check("【现实】\n我住在北京。","unknown")

class StubIndex:
    def __init__(self):self.fail=False
    def build(self,owner,world):
        if self.fail:raise RuntimeError("temporary encoder failure")
        return {"vectors_added":1,"directed_edges_added":0}

def demo():
    from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
    with tempfile.TemporaryDirectory() as d:
        g=Graph(Path(d)/"g.db")
        idx=SemanticIndex(g,BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a"),"bge-35bd35a")
        p=Pipeline(g,idx)
        r1=p.ingest("alice","first","我喜欢吃橘子。")
        r2=p.ingest("alice","second","我喜欢橘子。")
        r3=p.ingest("alice","story","小说：\n我喜欢橘子。")
        assert all(r["state"]=="ready" for r in (r1,r2,r3))
        assert r2["builds"]["real"]["directed_edges_added"]>=2,r2
        assert p.ingest("alice","second","我喜欢橘子。")["builds"]["real"]["vectors_added"]==0
        q=idx.retrieve("alice","real","我喜欢什么水果？",k=1,hops=3)
        assert {r["doc"] for r in q}=={"first","second"},q
        assert not g.facts("alice")
        print("actual BGE",r1["builds"],r2["builds"],r3["builds"],[(x["doc"],x["seed"],round(x["activation"],3)) for x in q])
        g.close()
if __name__=="__main__":
    r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(PipelineTests))
    if not r.wasSuccessful():raise SystemExit(1)
    demo()
