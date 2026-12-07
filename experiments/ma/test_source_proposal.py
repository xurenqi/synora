import pickle
import unittest
from collections import Counter
from source_proposal import SourceProposer

# Human-authored, exploratory examples. No source IDs in queries.
# target is evaluation-only; a negative query must abstain.
CASES = [
    ("在海边民宿买了一串风铃，夜里听它叮当响。",
     "在网上搜索风铃商品，后来没有下单。",
     "海边民宿那串风铃夜里响起来了。",
     "那个风铃", "学校音乐会挂了风铃。",
     "我从没在海边民宿买风铃。",
     "旅馆窗边那串会响的挂饰"),
    ("搬家那天楼下的橘猫一直跟着我。",
     "宠物店橱窗贴了一张橘猫海报。",
     "搬家那天楼下那只橘猫跟着我。",
     "那只橘猫", "邻居收养了一只橘猫。",
     "搬家那天楼下没有橘猫跟着我。",
     "换住处时遇到的那只黄毛小猫"),
    ("停电那晚点了蜡烛，大家围坐聊天。",
     "超市促销蜡烛，货架上摆了许多。",
     "停电那晚点蜡烛围坐聊天。",
     "那个蜡烛", "生日蛋糕上的蜡烛。",
     "停电那晚没有点蜡烛围坐聊天。",
     "断电以后靠烛光围在一起说话"),
    ("外婆留下的木勺裂开了，我舍不得扔。",
     "商店新到一批木勺和筷子。",
     "外婆留下的木勺裂开那件事。",
     "那个木勺", "露营时忘记带木勺。",
     "外婆没有留下裂开的木勺。",
     "姥姥的旧木制餐匙坏了"),
    ("考试结束后喝了一杯热茶，终于放松下来。",
     "咖啡店菜单上新增了热茶。",
     "考试结束后那杯热茶让我放松。",
     "那杯热茶", "上班路上买了热茶。",
     "考试结束后我没有喝热茶。",
     "考完试喝了暖暖的饮料"),
    ("旅行时买的陶杯，杯底画着一座山。",
     "购物网站展示了一款陶杯。",
     "旅行时买的陶杯杯底那座山。",
     "那个陶杯", "同事送了一只陶杯。",
     "旅行时没有买杯底画山的陶杯。",
     "出游带回有山峰图案的瓷器"),
]

def corpus(case):
    return {"a":case[0], "b":case[1], "c":"今天下午去超市买面包。",
            "d":"手机电量不足，回家充电。", "e":"明天工作安排很满。"}


def evaluate():
    out={}
    for kind,i,target in [("explicit",2,"a"),("ambiguous",3,None),
                          ("unseen",4,None),("negated",5,None),
                          ("paraphrase",6,"a")]:
        counts=Counter()
        for case in CASES:
            p=SourceProposer(corpus(case)).propose(case[i])
            got=p["ref"] if p else None
            counts["correct" if got==target else "miss" if got is None else "wrong"]+=1
        out[kind]=dict(counts)
    return out


class Tests(unittest.TestCase):
    def test_explicit(self):
        p=SourceProposer(corpus(CASES[0])).propose(CASES[0][2])
        self.assertEqual(p["ref"],"a")
        self.assertEqual(p["status"],"unverified")
    def test_ambiguity(self):
        self.assertIsNone(SourceProposer({"a":"风铃很好看","b":"风铃很好看"}).propose("风铃很好看"))
    def test_unknown(self):
        self.assertIsNone(SourceProposer(corpus(CASES[0])).propose("冰川企鹅"))
    def test_exclusion(self):
        p=SourceProposer(corpus(CASES[0])).propose(CASES[0][2],exclude=["a"])
        self.assertTrue(p is None or p["ref"]!="a")
    def test_readonly(self):
        m=SourceProposer(corpus(CASES[0])); before=pickle.dumps(m)
        m.propose(CASES[0][2]); self.assertEqual(before,pickle.dumps(m))
    def test_rename(self):
        rows=corpus(CASES[0]); r=SourceProposer(rows).propose(CASES[0][2])
        s=SourceProposer({"z"+k:v for k,v in reversed(list(rows.items()))}).propose(CASES[0][2])
        self.assertEqual(s["ref"],"z"+r["ref"])
    def test_invalid(self):
        self.assertRaises(ValueError,SourceProposer({}).propose,"x",margin=-1)


if __name__=="__main__":
    print(evaluate(),flush=True)
    unittest.main(verbosity=2)
