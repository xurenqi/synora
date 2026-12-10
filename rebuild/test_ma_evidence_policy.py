"""Contract tests for candidate selection and unchanged live MA behavior."""
import copy
import unittest
from .ma_runtime.evidence_policy import evaluate,diagnostics

def c(ref,body,sim=.82,**kw):
    return dict(id=ref,text=body,bge_dense=sim,cand_is_question=False,is_ack=False,subj_mismatch=False,**kw)
def run(q,ranked,legacy=None,rows=None,**kw):
    legacy=legacy if legacy is not None else [dict(ref=x["id"],origin="recent") for x in ranked[:3]]
    rows=rows if rows is not None else [dict(id=x["id"],text=x["text"]) for x in ranked]
    return evaluate(q,ranked,rows,legacy,**kw)

class EvidencePolicyTest(unittest.TestCase):
    def test_price_and_payment(self):
        rows=[c("x:user","我买了一双球鞋，花了399元。"),c("y:user","我用支付宝支付了球鞋费用。",.79)]
        self.assertEqual(run("我买球鞋花了多少钱？",rows)["refs"],("x:user",))
        self.assertEqual(run("球鞋是用什么方式付款的？",rows)["refs"],("y:user",))
    def test_missing_slot(self):
        rows=[c("x:user","我周六乘坐地铁5号线去看画展。")]
        self.assertEqual(run("我在哪个地铁站下车？",rows)["state"],"no_slot_support")
        self.assertEqual(run("我乘坐哪条地铁线？",rows)["refs"],("x:user",))
    def test_date_clock(self):
        rows=[c("x:user","我约了11月23日洗牙。")]
        self.assertEqual(run("洗牙约在哪一天？",rows)["refs"],("x:user",))
        self.assertEqual(run("洗牙约在几点？",rows)["refs"],())
    def test_model_serial(self):
        rows=[c("x:user","我的万用表型号是UT61E。")]
        self.assertEqual(run("万用表型号是什么？",rows)["refs"],("x:user",))
        self.assertEqual(run("万用表序列号是多少？",rows)["refs"],())
    def test_source_binding(self):
        ranked=[c("x:user","我买书花了30元。"),c("y:user","我买书花了60元。"),c("z:user","我买书花了20元。")]
        rows=[dict(id="x:user",text="我买书花了30元。"),dict(id="y:user",text="我买书花了40元。")]
        self.assertEqual(run("书花了多少钱？",ranked,rows=rows)["refs"],("x:user",))
    def test_user_source_and_uncertainty(self):
        ranked=[c("x:ai","你花了30元。"),c("y:user","我可能花了20元。"),c("z:user","我花了10元？"),c("w:user","我花了40元。",.79)]
        self.assertEqual(run("花了多少钱？",ranked)["refs"],("w:user",))
    def test_protected(self):
        ranked=[c("x:user","买书花了12元。"),c("y:user","我记错了，买书花了18元。")]
        legacy=[dict(ref="x:user",origin="recent"),dict(ref="y:user",origin="correction")]
        self.assertEqual(run("花了多少钱？",ranked,legacy)["refs"],("x:user","y:user"))
        self.assertEqual(run("花了多少钱？",ranked,literal=True)["state"],"protected_evidence")
        self.assertEqual(run("花了多少钱？",ranked,conflict="linked_correction")["state"],"protected_evidence")
    def test_unknown_slot_fallback(self):
        ranked=[c("x:user","我喜欢桂花糕。")]
        self.assertEqual(run("你还记得我爱吃什么吗？",ranked)["refs"],("x:user",))
    def test_bounded_and_no_mutation(self):
        ranked=[c(str(i)+":user","花了"+str(10+i)+"元。",.8) for i in range(10)]
        prev=copy.deepcopy(ranked)
        result=run("花了多少钱？",ranked)
        self.assertEqual(result["refs"],("0:user","1:user","2:user"))
        self.assertEqual(ranked,prev)
        self.assertFalse(result["query_plan_verified"])
        self.assertEqual(set(diagnostics(result)),{"policy","state","slots","before","after","retained","proposed_added","proposed_removed","query_plan_verified"})
    def test_weak_and_wrong_subject(self):
        wrong=c("x:user","他买书花了20元。");wrong["subj_mismatch"]=True
        ranked=[wrong,c("y:user","我买书花了100元。",.3)]
        self.assertEqual(run("我买书花了多少钱？",ranked)["refs"],())
if __name__=="__main__":unittest.main()
