import pickle
import unittest
from episode import EpisodeMA


CASES = [
    ("雨棚","眼镜","风铃","木勺","海边民宿","外婆家"),
    ("电梯","车站","橘猫","纸船","搬家那天","小时候"),
    ("键盘","雨伞","蓝莓","陶杯","烤蛋糕","旅行时"),
    ("海风","路灯","贝壳","围巾","海边沙滩","朋友送的"),
    ("书桌","窗帘","蜡烛","竹笛","停电那晚","学校演出"),
    ("月亮","闹钟","热茶","相册","考试结束","小学合影"),
]


def world(case, swap=False, mode="linked"):
    q, other, a, b, context_a, context_b = case
    m = EpisodeMA()
    for ref, text in [
        ("old-a", context_a+"记得"+a+"的那件事。"),
        ("old-b", context_b+"记得"+b+"的那件事。"),
        ("hard-a", "今天搜索"+a+"商品，没有购买。"),
        ("hard-b", "今天搜索"+b+"商品，没有购买。"),
        ("echo",q+"。"), ("other-echo",other+"。")]:
        m.observe(ref,text)
    for i in range(4):
        for j,cue in enumerate((q,other)):
            k=f"{i}-{j}"
            m.observe(k+"-cue",cue+"又出现了。")
        for j,word in enumerate((a,b)):
            k=f"{i}-{j}"
            prev=f"{i}-{1-j if swap else j}-cue"
            target=("old-a","old-b")[j]
            if mode=="missing": sources=()
            elif mode=="wrong": sources=(("hard-a","hard-b")[j],)
            elif mode=="ambiguous": sources=(target,("hard-a","hard-b")[j])
            else: sources=(target,)
            m.observe(k+"-reply","我又想起了"+word+"。",prev,sources)
    for i in range(10):
        m.observe("noise"+str(i),"今天普通的一天。")
    return m


def evaluate():
    out={}
    for mode in ("linked","missing","wrong","ambiguous"):
        correct=wrong=abstain=0
        for case in CASES:
            for swap in (False,True):
                m=world(case,swap,mode)
                target="old-b" if swap else "old-a"
                rows=m.activate(case[0],limit=1)
                if not rows: abstain+=1
                elif rows[0][0]==target: correct+=1
                else: wrong+=1
        out[mode]=(correct,wrong,abstain)
    return out


class Tests(unittest.TestCase):
    def test_reversal(self):
        for swap in (False,True):
            m=world(CASES[0],swap)
            self.assertEqual(m.activate("雨棚",limit=1)[0][0],"old-b" if swap else "old-a")
    def test_same_text(self):
        a,b=world(CASES[0]),world(CASES[0],True)
        self.assertEqual({r:v[0] for r,v in a.rows.items()},{r:v[0] for r,v in b.rows.items()})
    def test_missing(self):
        self.assertEqual(world(CASES[0],mode="missing").activate("雨棚"),[])
    def test_wrong_source(self):
        self.assertEqual(world(CASES[0],mode="wrong").activate("雨棚",limit=1)[0][0],"hard-a")
    def test_ambiguous(self):
        self.assertEqual(world(CASES[0],mode="ambiguous").activate("雨棚",limit=1),[])
    def test_null(self):
        self.assertEqual(world(CASES[0]).activate("冰川企鹅"),[])
    def test_replay(self):
        m=world(CASES[0]); before=pickle.dumps(m)
        self.assertFalse(m.observe("0-0-reply","我又想起了风铃。","0-0-cue",("old-a",)))
        self.assertRaises(ValueError,m.observe,"0-0-reply","changed")
        self.assertEqual(before,pickle.dumps(m))
    def test_readonly(self):
        m=world(CASES[0]); before=pickle.dumps(m)
        m.activate("雨棚")
        self.assertEqual(before,pickle.dumps(m))
    def test_delete(self):
        m=world(CASES[0]);m.remove("old-a")
        self.assertEqual(m.activate("雨棚"),[])
        self.assertRaises(ValueError,m.observe,"old-a","new")
    def test_invalid(self):
        m=EpisodeMA();before=pickle.dumps(m)
        self.assertRaises(ValueError,m.observe,"x","text",None,("missing",))
        self.assertEqual(before,pickle.dumps(m))


if __name__=="__main__":
    print(evaluate(),flush=True)
    unittest.main(verbosity=2)
