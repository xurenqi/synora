"""New synthetic cases for relation routing and conflict scope."""
import sqlite3,unittest
from rebuild import ma_advisor
from rebuild.ma_runtime import relation_candidates as g

class RelationScopeTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        CREATE TABLE rebuild_sessions(id TEXT PRIMARY KEY,owner TEXT);
        CREATE TABLE rebuild_session_options(session TEXT,deleted_at REAL);
        CREATE TABLE rebuild_turns(id TEXT PRIMARY KEY,session TEXT,prompt TEXT,
          answer TEXT,created REAL,event INTEGER,state TEXT);
        INSERT INTO rebuild_sessions VALUES('x','owner'),('y','owner'),('z','other');
        """)
        docs=[
          ("r01","x","我喜欢杏仁"),("r02","y","我不喜欢杏仁"),
          ("r03","x","杏仁属于坚果"),("r04","y","我爱去石榴剧场"),
          ("r05","x","石榴剧场位于东河路"),("r06","y","我拥有显微镜"),
          ("r07","x","显微镜属于光学器材"),("r08","x","林舟喜欢黑咖啡"),
          ("r09","y","林舟喜欢抹茶"),("r10","x","黑咖啡属于饮料"),
          ("r11","y","抹茶属于茶饮"),("r12","z","我拥有直升机"),
          ("r13","z","直升机属于航空器"),("r14","x","我喜欢桂花糕"),
          ("r15","y","桂花糕属于糕点"),("r16","x","我不喜欢芹菜"),
          ("r17","y","芹菜属于蔬菜"),("r18","x","我拥有皮划艇"),
          ("r19","x","小说里我拥有潜水艇")]
        for i,(ref,s,body) in enumerate(docs):
            self.db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?)",
                         (ref,s,body,"收到。",i+1,i,"done"))
        for o in ("owner","other"):
            g.sync(self.db,o,ma_advisor.history(self.db,o,"",before=100))
    def tearDown(self):
        self.db.close()
    def query(self,q,visible=()):
        return g.shadow_query(self.db,"owner",q,
            ma_advisor.history(self.db,"owner","",before=100),visible,"current")
    def test_slot_mismatch(self):
        for q in ("我拥有的潜水艇是什么型号？","我拥有的皮划艇多少钱？",
                  "我喜欢的桂花糕是什么品牌？","我喜欢的杏仁在哪里买？"):
            self.assertEqual(self.query(q)["state"],"unsupported",q)
    def test_visits_separate(self):
        r=self.query("我爱去的地方位于哪里？")
        self.assertEqual((r["state"],r["evidence_count"],r["path_count"]),("candidate_path",2,1))
        self.assertEqual(r["conflict_count"],0)
    def test_visible_conflict_retained(self):
        for visible in ([],["r02"],["r01"]):
            r=self.query("我喜欢的东西属于哪类？",visible)
            self.assertEqual(r["state"],"candidate_path_with_conflict")
            self.assertEqual(r["conflict_count"],1)
            self.assertEqual(r["path_count"],1)
    def test_ambiguous_name(self):
        r=self.query("林舟喜欢的东西属于哪类？")
        self.assertEqual(r["state"],"ambiguous_subject")
        self.assertEqual(r["evidence_count"],0)
    def test_negative_path(self):
        r=self.query("我不喜欢的东西属于哪类？")
        self.assertEqual(r["state"],"candidate_path_with_conflict")
        self.assertEqual(r["path_count"],1)
    def test_no_partial_two_hop(self):
        r=self.query("我拥有的物品属于哪类？")
        self.assertEqual((r["evidence_count"],r["path_count"]),(2,1))
        b=g.bundle(self.db,"owner","我","owns",second="category",polarity=1)
        self.assertEqual({e["ref"] for e in b["evidence"]},{"r06:user","r07:user"})
    def test_visible_projection(self):
        r=self.query("我拥有的物品属于哪类？",["r07"])
        self.assertEqual((r["evidence_count"],r["path_count"],r["visible_path_count"]),(1,0,1))
    def test_all_visible(self):
        r=self.query("我拥有的物品属于哪类？",["r06","r07"])
        self.assertEqual((r["evidence_count"],r["path_count"],r["visible_path_count"]),(0,0,1))
    def test_unknown_time(self):
        self.assertEqual(self.query("我曾经拥有的物品属于哪类？")["state"],"unsupported")
    def test_source_deleted(self):
        self.db.execute("UPDATE rebuild_turns SET state='failed' WHERE id='r07'")
        self.assertEqual(self.query("我拥有的物品属于哪类？")["state"],"missing")
    def test_version_refresh(self):
        self.db.execute("UPDATE "+g.TABLE+" SET version=1 WHERE owner='owner'")
        self.assertEqual(self.query("我拥有的物品属于哪类？")["state"],"unsupported")
        g.sync(self.db,"owner",ma_advisor.history(self.db,"owner","",before=100))
        self.assertEqual(self.query("我拥有的物品属于哪类？")["state"],"candidate_path")
    def test_source_is_tentative(self):
        r=g.bundle(self.db,"owner","我","owns",second="category",polarity=1)
        self.assertFalse(r["sufficient"] or r["identity_verified"] or r["query_plan_verified"])
        self.assertTrue(all(x["status"]=="unreviewed_source_candidate" for x in r["evidence"]))

if __name__=="__main__":unittest.main()
