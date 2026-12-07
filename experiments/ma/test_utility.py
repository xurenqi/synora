import random
import unittest
import pickle
from utility import UtilityRanker


def features(rng):
    return dict(zip(UtilityRanker.schema,[rng.random() for _ in range(5)]))


def label(f):
    # Synthetic utility oracle, not human judgments.
    return int(2*f["goal_match"]+f["novelty"]+.5*f["specificity"]
               -1.5*f["echo"]-2*f["context_conflict"]>.3)


def train():
    rng=random.Random(801)
    m=UtilityRanker()
    rows=[features(rng) for _ in range(1200)]
    m.fit([(f,label(f)) for f in rows])
    return m


def evaluate():
    rng=random.Random(802)
    m=train()
    result={k:0 for k in ("baseline_correct","utility_correct","abstain",
                          "wrong","null_selected","null_abstain","rename_changed")}
    # Exactly one useful candidate, four admitted distractors, p-values tied.
    for i in range(200):
        pos=features(rng)
        while not label(pos): pos=features(rng)
        fs=[pos]
        while len(fs)<5:
            f=features(rng)
            if not label(f): fs.append(f)
        rng.shuffle(fs)
        rows=[{"ref":str(j),"features":f} for j,f in enumerate(fs)]
        target=next(r["ref"] for r in rows if label(r["features"]))
        result["baseline_correct"]+=target=="0"
        got=m.select(rows)
        result["utility_correct"]+=bool(got and got[0][0]==target)
        result["abstain"]+=not got
        result["wrong"]+=bool(got and got[0][0]!=target)
        renamed=[dict(r,ref="r"+str(4-int(r["ref"]))) for r in rows[::-1]]
        new=m.select(renamed)
        result["rename_changed"]+=bool(got)!=bool(new) or bool(got and new and
                                                   int(got[0][0])+int(new[0][0][1:])!=4)
    for i in range(200):
        fs=[]
        while len(fs)<5:
            f=features(rng)
            if not label(f): fs.append(f)
        got=m.select([{"ref":str(j),"features":f} for j,f in enumerate(fs)])
        result["null_selected"]+=bool(got)
        result["null_abstain"]+=not got
    return result


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.m=train()
    def row(self,ref,**kw):
        return {"ref":ref,"features":dict.fromkeys(UtilityRanker.schema,0.)|kw}
    def test_goal(self):
        self.assertGreater(self.m.score(self.row("a",goal_match=1)["features"]),
                           self.m.score(self.row("b",echo=1)["features"]))
    def test_conflict(self):
        a=self.row("a",goal_match=1,context_conflict=1)
        b=self.row("b",goal_match=1)
        self.assertGreater(self.m.score(b["features"]),self.m.score(a["features"]))
    def test_tie(self):
        self.assertEqual(self.m.select([self.row("a",goal_match=1),
                                       self.row("b",goal_match=1)]),[])
    def test_gate(self): self.assertEqual(self.m.select([]),[])
    def test_readonly(self):
        before=pickle.dumps(self.m)
        self.m.select([self.row("a",goal_match=1)])
        self.assertEqual(before,pickle.dumps(self.m))
    def test_duplicate(self):
        self.assertRaises(ValueError,self.m.select,[self.row("a"),self.row("a")])
    def test_invalid(self):
        self.assertRaises(ValueError,self.m.score,self.row("a",echo=float("nan"))["features"])
    def test_untrained(self):
        self.assertRaises(ValueError,UtilityRanker().score,self.row("a")["features"])
    def test_labels(self):
        self.assertRaises(ValueError,UtilityRanker().fit,[(self.row("a")["features"],1)])
    def test_rename(self):
        a=self.row("a",goal_match=1,novelty=1)
        b=self.row("b",echo=1)
        self.assertEqual(self.m.select([a,b])[0][0],"a")
        self.assertEqual(self.m.select([dict(b,ref="a"),dict(a,ref="z")])[0][0],"z")


if __name__=="__main__":
    print(evaluate(),flush=True)
    unittest.main(verbosity=2)
