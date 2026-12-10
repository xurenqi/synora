"""Cross-surface acceptance, same lexical engine and owner source window."""
import os,unittest,time
from unittest.mock import patch
from rebuild import ma_advisor,ma_persistent,ma_concept_map,ma_star_map
from rebuild.ma_runtime import lexical_adapter as la
from rebuild.ma_runtime.encoder import call_ma_bridge

EVENTS=[
 dict(id="a:user",text="新宠物叫绫栩。",parent="",day=1),
 dict(id="a:ai",text="绫栩喜欢桃。",parent="a:user",day=1),
 dict(id="b:user",text="我给绫栩买了玩具。",parent="a:ai",day=2),
 dict(id="b:ai",text="绫栩喜欢在院子玩。",parent="b:user",day=2),
 dict(id="c:user",text="我喜欢喝牛奶。",parent="",day=3)]
class SyncedSurfaces(unittest.TestCase):
    def test_shared_cues(self):
        with patch.dict(os.environ,{"SYNORA_MA_TOKENIZER":"lexical"}):
            out=ma_persistent.invoke("sync",None,events=EVENTS,query="绫栩",day=4)
            st=out["state"]
            bridge=call_ma_bridge(dict(rows=EVENTS,queries=[dict(qid="q",q="绫栩",day=4,visible=[])],previous=["喝牛奶"],now=4*86400000))
            expected=dict(zip([r["id"] for r in EVENTS],st["index"]["words"]))
            self.assertEqual(bridge["cuesByRow"],expected)
            self.assertEqual(bridge["results"][0]["cues"],["绫栩"])
            self.assertIn("牛奶",bridge["previousCues"][0])
            self.assertTrue(bridge["results"][0]["pools"]["A"])
            fallback=ma_advisor.run_worker(dict(events=EVENTS,query="绫栩",day=4))
            self.assertEqual([r["ref"] for r in fallback["candidates"]],[r["id"] for r in bridge["results"][0]["pools"]["A"]])
            raw=ma_star_map.project(st,4)
            concept=ma_concept_map.project(EVENTS,day=4)
            self.assertEqual(raw["tokenizer"],la.VERSION)
            self.assertEqual(concept["tokenizer"],la.VERSION)
            a={n["label"] for n in raw["nodes"]}
            b={n["label"] for n in concept["nodes"]}
            self.assertTrue({"绫栩","牛奶"}<=b<=a)
            self.assertEqual(ma_concept_map.isolated(EVENTS,day=4),concept)
            other=ma_concept_map.project([dict(id="z",text="独立的钢琴",parent="",day=1)],day=4)
            self.assertNotIn("绫栩",{n["label"] for n in other["nodes"]})
    def test_rollback(self):
        with patch.dict(os.environ,{"SYNORA_MA_TOKENIZER":"bigram"}):
            bridge=call_ma_bridge(dict(rows=EVENTS,queries=[dict(qid="q",q="绫栩",day=4,visible=[])],now=4*86400000))
            self.assertEqual(ma_concept_map.project(EVENTS,day=4)["tokenizer"],"jieba-concept-v1")
            self.assertIn("栩喜",bridge["cuesByRow"]["a:ai"])
    def test_realistic_window(self):
        rows=[dict(id=str(i),text=("我今天检查了"+EVENTS[i%5]["text"]+"朋友正在整理相关资料。")*(1+i%4),parent=str(i-1) if i else "",day=1+i/256) for i in range(256)]
        with patch.dict(os.environ,{"SYNORA_MA_TOKENIZER":"lexical"}):
            t=time.perf_counter()
            graph=ma_concept_map.isolated(rows,day=4)
            print("WINDOW seconds",round(time.perf_counter()-t,3),"nodes",len(graph["nodes"]),"status",graph["status"])
            self.assertEqual(graph["status"],"ready")
            self.assertEqual(graph["source_events"],256)
if __name__=="__main__":unittest.main()
