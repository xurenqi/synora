"""Integration tests using original Graph, Pipeline and AnnotationStore."""
import tempfile,unittest
from pathlib import Path
from graph import Graph,key
from ingest import Pipeline
from source_annotation import Source,AnnotationStore
from identity_bridge import IdentityBridge

class Index:
    def build(self,owner,world):return {"vectors_added":0,"directed_edges_added":0}

class Tests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.path=Path(self.t.name)/"g.db"
        self.open();self.n=0
    def open(self):
        self.g=Graph(self.path);self.a=AnnotationStore(Pipeline(self.g,Index()));self.b=IdentityBridge(self.a)
    def tearDown(self):self.g.close();self.t.cleanup()
    def reg(self,i,l,owner="alice",world="real"):self.b.register(owner,world,i,l)
    def proposal(self,sub,pred,obj,pol=1,mode="real",role="user",nature="real",owner="alice",ref=None):
        self.n+=1
        text=sub+("不" if pol==-1 else "")+pred+obj+"。"
        s=Source(owner,ref or "turn:"+str(self.n),role,mode,text)
        self.a.ingest_source(s)
        payload=dict(spans=[dict(segment=0,nature=nature,score=.9)],claims=[dict(segment=0,evidence=text,subject_role="speaker" if sub=="我" else "mentioned",subject=sub,predicate=pred,object=obj,polarity=pol,nature=nature,score=.9)])
        self.a.apply(s,"fixture",0,payload)
        c=self.a.relations(owner,s.doc)[0]
        return s,key(c)
    def accept(self,p,sid,oid):
        s,i=p;return self.b.review(s.owner,s.doc,"fixture",i,sid,oid,"review:"+s.ref)
    def base(self):
        for i,l in [("authenticated_user","用户"),("orange","橘子"),("apple","苹果"),("fruit","水果"),("citrus","柑橘"),("other","工具")]:self.reg(i,l)
    def query(self,subject="authenticated_user",r1="likes",r2="category"):
        return self.b.paths("alice","real",subject,r1,r2)
    def link(self,sub,pred,obj,sid,oid,**kw):return self.accept(self.proposal(sub,pred,obj,**kw),sid,oid)
    def test_pending(self):
        self.base();self.proposal("我","喜欢","橘子");self.assertEqual(self.query()["state"],"missing_path")
        self.assertEqual(self.g.facts("alice"),[])
    def test_multi_value(self):
        self.base();a=self.link("我","喜欢","橘子","authenticated_user","orange")
        b=self.link("橘子","属于","水果","orange","fruit")
        self.link("橘子","属于","柑橘","orange","citrus")
        self.link("我","喜欢","苹果","authenticated_user","apple")
        self.link("苹果","属于","水果","apple","fruit")
        r=self.query();self.assertEqual(r["state"],"resolved")
        self.assertEqual({x[2] for x in r["paths"]},{"fruit","citrus"})
        self.assertIn([a,b], [x[:2] for x in r["paths"]]);self.assertEqual(len(r["paths"]),3)
        self.assertEqual(self.g.facts("alice"),[])
    def test_single_conflict(self):
        for i,l in [("p","张三"),("a","医生"),("b","教师"),("c","职业")]:self.reg(i,l)
        self.link("张三","现任职业","医生","p","a");self.link("张三","现任职业","教师","p","b")
        self.link("医生","属于","职业","a","c")
        self.assertEqual(self.query("p","current_role")["state"],"conflicting")
    def test_negative(self):
        self.base();self.link("我","喜欢","橘子","authenticated_user","orange")
        self.link("我","喜欢","橘子","authenticated_user","orange",pol=-1)
        self.link("橘子","属于","水果","orange","fruit")
        self.assertEqual(self.query()["state"],"conflicting")
    def test_partial(self):
        self.base();self.link("我","喜欢","橘子","authenticated_user","orange");self.link("我","喜欢","苹果","authenticated_user","apple")
        self.link("橘子","属于","水果","orange","fruit")
        r=self.query();self.assertEqual(r["state"],"partial");self.assertEqual(r["missing"],["apple"])
    def test_unknown_cardinality(self):
        for i,l in [("p","园区"),("a","甲地"),("b","乙地"),("c","区域")]:self.reg(i,l)
        for i,l in [("a","甲地"),("b","乙地")]:
            self.link("园区","位于",l,"p",i);self.link(l,"属于","区域",i,"c")
        self.assertEqual(self.query("p","located_in")["state"],"ambiguous_cardinality")
    def test_homonym(self):
        self.base();self.reg("device","橘子")
        self.link("我","喜欢","橘子","authenticated_user","orange")
        self.link("橘子","属于","工具","device","other")
        self.assertEqual(self.query()["state"],"missing_path")
        self.link("橘子","属于","水果","orange","fruit")
        self.assertEqual({p[2] for p in self.query()["paths"]},{"fruit"})
    def test_reject_auto(self):
        self.base()
        with self.assertRaises(ValueError):self.accept(self.proposal("我","喜欢","橘子",mode="auto"),"authenticated_user","orange")
    def test_reject_assistant(self):
        self.base()
        with self.assertRaises(ValueError):self.accept(self.proposal("我","喜欢","橘子",role="assistant"),"authenticated_user","orange")
    def test_reject_wrong_binding(self):
        self.base();self.reg("other_user","我")
        p=self.proposal("我","喜欢","橘子")
        with self.assertRaises(ValueError):self.accept(p,"other_user","orange")
        with self.assertRaises(ValueError):self.accept(p,"authenticated_user","apple")
    def test_fiction(self):
        self.base();p=self.proposal("我","喜欢","橘子",mode="fiction",nature="fiction")
        w="fiction:"+p[0].doc
        self.reg("narrator","我",world=w);self.reg("orange","橘子",world=w)
        self.accept(p,"narrator","orange")
        self.assertEqual(self.query()["state"],"missing_path")
        self.assertEqual(self.g.db.execute("SELECT world FROM identity_claims").fetchone()[0],w)
    def test_owner(self):
        self.base();p=self.proposal("我","喜欢","橘子",owner="bob")
        with self.assertRaises(ValueError):self.accept(p,"authenticated_user","orange")
        self.assertEqual(self.query()["state"],"missing_path")
    def test_withdraw_reopen(self):
        self.base();a=self.link("我","喜欢","橘子","authenticated_user","orange")
        p=self.proposal("橘子","属于","水果");b=self.accept(p,"orange","fruit")
        self.assertEqual(self.accept(p,"orange","fruit"),b)
        self.g.close();self.open();self.assertEqual(self.query()["state"],"resolved")
        self.assertEqual(self.b.withdraw("alice","real",b),1)
        self.assertEqual(self.query()["state"],"missing_path")
        self.assertEqual(self.b.withdraw("alice","real",b),0)
        with self.assertRaises(ValueError):self.accept(p,"orange","fruit")
    def test_bad_edge(self):
        self.base();self.reg("device","橘子")
        a=self.link("我","喜欢","橘子","authenticated_user","orange")
        b=self.link("橘子","属于","工具","device","other")
        self.g.db.execute("INSERT INTO identity_links VALUES(?,?,?,?)",("alice","real",a,b));self.g.db.commit()
        self.assertEqual(self.query()["state"],"missing_path")
    def test_reverse_ingest(self):
        self.base();self.link("橘子","属于","水果","orange","fruit")
        self.link("我","喜欢","橘子","authenticated_user","orange")
        self.assertEqual(self.query()["state"],"resolved")

if __name__=="__main__":unittest.main(verbosity=2)
