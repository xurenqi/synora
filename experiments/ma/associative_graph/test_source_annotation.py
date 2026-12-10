"""Contract tests: synthetic organizer responses, real graph pipeline optional."""
import tempfile,unittest
from pathlib import Path
from graph import Graph
from ingest import Pipeline
from source_annotation import Source,sections,request,AnnotationStore

class Index:
    def build(self,owner,world):return {"vectors_added":0,"directed_edges_added":0}

def proposal(text,subject="我",obj="医生",nature="real",role="speaker",pred="职业",segment=0):
    return dict(spans=[dict(segment=segment,nature=nature,score=.9)],claims=[dict(segment=segment,evidence=text,subject_role=role,subject=subject,predicate=pred,object=obj,polarity=1,nature=nature,score=.9)])

class AnnotationTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.g=Graph(Path(self.t.name)/"g.db")
        self.a=AnnotationStore(Pipeline(self.g,Index()))
    def tearDown(self):self.g.close();self.t.cleanup()
    def s(self,body="我是一名医生。",role="user",mode="real",ref="turn:1",owner="alice"):
        x=Source(owner,ref,role,mode,body);self.a.ingest_source(x);return x
    def apply(self,s,p,part=0,version="fixture-v1"):return self.a.apply(s,version,part,p)
    def test_same_text_different_source(self):
        text="我是一名医生。"
        for i,(role,mode) in enumerate([("user","real"),("user","fiction"),("import","quote"),("assistant","real"),("user","auto")]):
            s=self.s(text,role,mode,ref=f"turn:{i}")
            self.apply(s,proposal(text))
            r=self.a.relations(s.owner,s.doc)[0]
            self.assertEqual(r["subject_id"]=="authenticated_user",(role,mode)==("user","real"))
            self.assertEqual(r["effective_nature"],mode if mode in {"fiction","quote"} else "real")
        self.assertEqual(self.g.facts("alice"),[])
    def test_third_party(self):
        s=self.s("我的姐姐是医生。")
        self.apply(s,proposal(s.body,subject="姐姐",role="mentioned"))
        self.assertTrue(self.a.relations(s.owner,s.doc)[0]["subject_id"].startswith("mention:"))
    def test_narrator(self):
        s=self.s(mode="fiction")
        self.apply(s,proposal(s.body,role="narrator",nature="fiction"))
        self.assertNotEqual(self.a.relations(s.owner,s.doc)[0]["subject_id"],"authenticated_user")
    def test_group(self):
        s=self.s("我们都是医生。")
        self.apply(s,proposal(s.body,subject="我们"))
        self.assertEqual(self.a.relations(s.owner,s.doc)[0]["subject_id"],"unresolved_group")
    def test_ambiguous_pronoun(self):
        s=self.s("她是医生。")
        self.apply(s,proposal(s.body,subject="她",role="mentioned"))
        self.assertTrue(self.a.relations(s.owner,s.doc)[0]["subject_id"].startswith("unresolved:"))
    def test_fabricated_object(self):
        s=self.s()
        with self.assertRaises(ValueError):self.apply(s,proposal(s.body,obj="教师"))
    def test_fabricated_evidence(self):
        s=self.s()
        with self.assertRaises(ValueError):self.apply(s,proposal("我是一名医生，也是教师。"))
    def test_duplicate_evidence(self):
        s=self.s("我是一名医生。我是一名医生。")
        with self.assertRaises(ValueError):self.apply(s,proposal("我是一名医生。"))
    def test_conflicting_label(self):
        s=self.s();p=proposal(s.body);p["spans"][0]["nature"]="fiction"
        with self.assertRaises(ValueError):self.apply(s,p)
    def test_foreign_segment(self):
        s=self.s()
        with self.assertRaises(ValueError):self.apply(s,proposal(s.body,segment=9))
    def test_forged_identity(self):
        s=self.s();p=proposal(s.body);p["claims"][0]["owner"]="bob"
        with self.assertRaises(ValueError):self.apply(s,p)
    def test_source_integrity(self):
        s=self.s();b=Source("alice",s.ref,s.role,s.mode,"我不是医生。")
        with self.assertRaises(ValueError):self.apply(b,proposal(b.body))
    def test_owner(self):
        s=self.s();self.apply(s,proposal(s.body))
        self.assertEqual(self.a.relations("bob",s.doc),[])
        with self.assertRaises(ValueError):self.apply(Source("bob",s.ref,s.role,s.mode,s.body),proposal(s.body))
    def test_retry_and_revision(self):
        s=self.s();p=proposal(s.body)
        self.assertEqual(self.apply(s,p),1);self.assertEqual(self.apply(s,p),0)
        p["claims"][0]["score"]=.8
        with self.assertRaises(ValueError):self.apply(s,p)
        self.assertEqual(self.apply(s,p,version="fixture-v2"),1)
        self.assertEqual(len(self.a.relations("alice",s.doc)),2)
    def test_mixed_long_batched(self):
        lines=["【现实】\n","我喜欢橘子。\n","【小说】\n","我是一名医生。\n","【引用】\n","她说她喜欢苹果。\n"]+["树影在水面缓缓移动。\n"]*70
        s=self.s("".join(lines),mode="mixed")
        q=request(s,0);self.assertEqual(len(q["segments"]),8)
        self.assertEqual("".join(x["text"] for x in sections(s)),s.body)
        p=proposal("我喜欢橘子。",obj="橘子",pred="喜欢",segment=1)
        self.apply(s,p)
        # No inferred reality gets authenticated subject identity in mixed mode.
        self.assertNotEqual(self.a.relations("alice",s.doc)[0]["subject_id"],"authenticated_user")
        p2=proposal("我是一名医生。",nature="fiction",role="narrator",segment=3)
        self.apply(s,p2,version="fixture-v2")
        self.apply(s,{"spans":[{"segment":8,"nature":"unknown","score":.5}],"claims":[]},part=1)
        self.assertEqual(len(self.a.relations("alice",s.doc)),2)
        self.assertEqual(self.g.facts("alice"),[])
    def test_atomic_bad_claim(self):
        s=self.s();p=proposal(s.body);bad=dict(p["claims"][0],object="教师");p["claims"].append(bad)
        with self.assertRaises(ValueError):self.apply(s,p)
        self.assertEqual(self.a.relations("alice",s.doc),[])
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM annotation_batches").fetchone()[0],0)

if __name__=="__main__":unittest.main(verbosity=2)
