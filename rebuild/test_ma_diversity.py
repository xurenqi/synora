"""Diverse historical leads and recall dispatch: real BGE, simulated providers."""
import os
import time
import unittest
import numpy as np
from rebuild import ma_unified

def item(ref,text,score,sim,question=False):
    return dict(id=ref,text=text,joint_score=score,bge_dense=sim,bge_qa_ctx=sim,
                cand_is_question=question,is_ack=False,subj_mismatch=False,
                slot_miss=False,scalar_unmet=False)

class DiversityTests(unittest.TestCase):
    def test_distinct_relevant_not_padded(self):
        a=item("a:user","我喜欢什么水果？",1,.85,True)
        b=item("b:user","我喜欢什么水果?",.99,.85,True)
        c=item("c:user","我喜欢橘子。",.8,.65)
        d=item("d:user","我常买柑橘。",.7,.64)
        e=item("e:user","电脑风扇。",.1,.1)
        ranked=[a,b,c,d,e]
        vectors={a["id"]:np.array([1.,0.,0.]),b["id"]:np.array([1.,0.,0.]),
                 c["id"]:np.array([.6,.8,0.]),d["id"]:np.array([.6,0.,.8]),
                 e["id"]:np.array([0.,0.,1.])}
        chosen=ma_unified.diverse_leads(ranked,vectors,a)
        self.assertEqual({v["id"] for v in chosen},{a["id"],c["id"],d["id"]})
        self.assertEqual(len(ma_unified.diverse_leads([a,b,e],vectors,a)),1)
        self.assertEqual(len(ma_unified.diverse_leads(ranked,vectors,a,("c:user","d:user"))),1)

    def test_recall_cue(self):
        for q in ("我喜欢什么水果？","你好，我喜欢吃什么水果","我喜欢吃什么水果来着？","你还记得我吗？","我以前说过什么？"):
            self.assertTrue(ma_unified.recall_cue(q),q)
        for q in ("你好","什么水果含维生素C？","我应该怎么做？","我喜欢橘子。"):
            self.assertFalse(ma_unified.recall_cue(q),q)
        p=ma_unified.propose(([],set(),{},{}),"owner","request","我喜欢什么水果？",{"route":"A"},time.time(),[])
        self.assertTrue(p["diagnostics"]["review_required"])
        p=ma_unified.propose(([],set(),{},{}),"owner","request","你好",{"route":"A"},time.time(),[])
        self.assertFalse(p["diagnostics"]["review_required"])

    @unittest.skipUnless(os.getenv("SYNORA_MA_MODEL_CACHE"),"requires local BGE")
    def test_repeated_questions_do_not_crowd_out_fact(self):
        now=time.time()
        texts=["我喜欢橘子。","记住了，你喜欢橘子。","你好，我喜欢吃什么水果？","我暂时不知道。",
               "我喜欢什么水果？","我不清楚。","你好，我喜欢吃什么水果","不确定。",
               "我今天修了电脑风扇。","收到。","水果摊有新鲜柑橘。","不错。"]
        rows=[]
        for i,t in enumerate(texts):
            role="user" if i%2==0 else "ai"
            turn=str(i//2)
            rows.append(dict(id=turn+":"+role,text=t,parent=(turn+":user" if role=="ai" else ""),
                             day=(now-(len(texts)-i)*60)/86400))
        for q in ("我喜欢什么水果？","你好，我喜欢吃什么水果"):
            p=ma_unified.propose((rows,set(),{},{}),"owner","request",q,{"route":"A"},now,[])
            refs=[x["ref"] for x in p["candidates"]]
            print("diverse_fixture",q,refs,p["diagnostics"])
            self.assertIn("0:user",refs)
            self.assertLessEqual(len(refs),3)
            self.assertTrue(p["diagnostics"]["review_required"] or p["diagnostics"]["semantic_context_eligible"])
            self.assertNotIn("4:user",refs)
            # Repeated paraphrases of an unanswered question are one clue,
            # not independent evidence.
            self.assertLessEqual(sum(ref in ("1:user","2:user","3:user") for ref in refs),1)

if __name__=="__main__":
    unittest.main()
