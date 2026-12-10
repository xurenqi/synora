"""New observer integration tests against actual fitted model."""
import tempfile,unittest
from pathlib import Path
from graph import Graph
from semantic import SemanticIndex
from ingest import Pipeline
from context_observer import ContextObserver
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder

class ObserveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.enc=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a")
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.g=Graph(Path(self.t.name)/"memory.db")
        self.p=Pipeline(self.g,SemanticIndex(self.g,self.enc,"bge-35bd35a"))
        self.o=ContextObserver(self.p,self.enc,"context-c4d32de/context_head.npz")
    def tearDown(self):self.g.close();self.t.cleanup()
    def test_mixed(self):
        text="【现实】\n我喜欢橘子。\n【小说】\n我在月球上建了一座花园。\n【引用】\n她说她喜欢苹果。"
        r=self.o.ingest("alice","mixed",text,mode="mixed")
        self.assertEqual([s["nature"] for s in r["spans"]],["real","fiction","quote"])
        self.assertEqual(len(r["context_hints"]),6)
        self.assertTrue(all(text[x["lo"]:x["hi"]].strip() for x in r["context_hints"]))
        self.assertEqual(self.g.facts("alice"),[])
        self.assertEqual(self.o.observe("alice","mixed"),r["context_hints"])
        self.assertEqual({x["object"] for x in self.p.proposals("alice","mixed")},{"橘子"})
    def test_unknown(self):
        r=self.o.ingest("alice","story","我走进了森林，推开那座古老的木门。")
        self.assertEqual(r["spans"][0]["nature"],"unknown")
        self.assertEqual(self.g.facts("alice"),[])
        self.assertEqual(len(r["context_hints"]),1)
    def test_explicit_fiction(self):
        r=self.o.ingest("alice","novel","我喜欢橘子。",mode="fiction")
        self.assertEqual(r["spans"][0]["nature"],"fiction")
        self.assertEqual(self.p.proposals("alice","novel"),[])
    def test_long(self):
        text="暮色之中，旅人走向山顶。"*70
        r=self.o.ingest("alice","long",text)
        hs=r["context_hints"]
        self.assertEqual("".join(text[h["lo"]:h["hi"]] for h in hs),text)
        self.assertTrue(all(h["hi"]-h["lo"]<=256 for h in hs))
    def test_owner(self):
        self.o.ingest("alice","same","我喜欢橘子。")
        with self.assertRaises(ValueError):self.o.observe("bob","same")
    def test_retry(self):
        a=self.o.ingest("alice","x","我喜欢橘子。")
        b=self.o.ingest("alice","x","我喜欢橘子。")
        self.assertEqual(a["context_hints"],b["context_hints"])
        self.assertEqual(b["builds"]["real"]["vectors_added"],0)

if __name__=="__main__":unittest.main(verbosity=2)
