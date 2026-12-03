"""Characterize multi-pair discovery boundaries without changing contracts.

The tests deliberately distinguish structural acceptance from semantic
correctness and vocabulary approval from later claim application.
All responses are synthetic; no provider transport.
"""
import json
import unittest
from copy import deepcopy
from synora import vocabulary_discovery as v1
from synora import vocabulary_discovery_compact as compact
from synora.scope_vocabulary import ScopeVocabulary,UnknownScope
from synora.store import Conflict,encode
from synora.claim_proposal import _digest
from evals.vocabulary_discovery_wire_pairs import response
import test_vocabulary_discovery as fixture

BASE={"manuals":{"audience":{"aliases":[],"values":{"operator":[],"supervisor":[],"audit":[]}},
                 "purpose":{"aliases":[],"values":{"audit":[],"training":[]}}}}
def data(pairs,observation="阅读对象是受众字段。审计用途不同于审计受众。"):
    return {"observation":observation,"claims":[],"unknown":[
        {"topic":"manuals","dimension":d,"value":v} for d,v in pairs],
        "vocabulary":deepcopy(BASE)}

def item(d,v,kind,cd="",cv="",quote="阅读对象是受众字段"):
    return {"topic":"manuals","dimension":d,"value":v,"kind":kind,
            "canonical_dimension":cd,"canonical_value":cv,
            "quote":"" if kind=="uncertain" else quote,"rationale":"合成判定"}

def compact_items(d,items):
    handles,targets=compact._catalog(d);out=[]
    for x in items:
        pid=next(k for k,p in handles.items() if all(p[f]==x[f] for f in ("topic","dimension","value")))
        kind=x["kind"];y={"pair":pid,"kind":kind,"rationale":x["rationale"]}
        if kind!="uncertain":y["quote"]=x["quote"]
        if kind in ("dimension_alias","value_alias"):
            y["kind"]="alias"
            y["target"]=next(k for k,t in targets.items() if t==(pid,kind,x["canonical_dimension"],x["canonical_value"]))
        out.append(y)
    return out

class MultiPairContractBoundaries(unittest.TestCase):
    def both(self,d,items,expected,diagnostic=None):
        a,ac=v1._decode_diagnostic(response(v1.NAME,items),d)
        b,bc=compact._decode_diagnostic(response(compact.NAME,compact_items(d,items)),d)
        self.assertEqual(a,b)
        self.assertEqual((ac,bc),(diagnostic,diagnostic))
        self.assertEqual(a["status"],expected)
        return a

    def test_semantically_wrong_alias_can_be_structurally_valid(self):
        d=data([("reader","audit")])
        _,targets=compact._catalog(d)
        self.assertEqual({x[2:] for x in targets.values()},{("audience","audit"),("purpose","audit")})
        good=item("reader","audit","dimension_alias","audience","audit")
        wrong=item("reader","audit","dimension_alias","purpose","audit")
        a=self.both(d,[good],"candidate")
        b=self.both(d,[wrong],"candidate")
        self.assertNotEqual(a["spec"],b["spec"])
        # Both are representable; evidence membership is not equivalence.
        self.assertEqual(ScopeVocabulary(b["spec"]).normalize("manuals",{"reader":"audit"}),{"purpose":"audit"})

    def test_multiple_values_share_one_consistent_dimension_alias(self):
        d=data([("reader","operator"),("reader","supervisor")])
        xs=[item("reader",x,"dimension_alias","audience",x) for x in ("operator","supervisor")]
        r=self.both(d,xs,"candidate")
        self.assertEqual(r["spec"]["manuals"]["audience"]["aliases"],["reader"])
        self.assertEqual(ScopeVocabulary(r["spec"]).normalize("manuals",{"reader":"supervisor"}),{"audience":"supervisor"})
        rev=self.both(d,list(reversed(xs)),"candidate")
        self.assertEqual(r["spec"],rev["spec"])

    def test_incompatible_alias_destinations_rejected(self):
        d=data([("reader","operator"),("reader","audit")])
        xs=[item("reader","operator","dimension_alias","audience","operator"),
            item("reader","audit","dimension_alias","purpose","audit")]
        self.both(d,xs,"invalid","mapping_conflict")

    def test_new_dimension_and_alias_same_identifier_rejected(self):
        d=data([("reader","operator"),("reader","intern")])
        xs=[item("reader","operator","dimension_alias","audience","operator"),
            item("reader","intern","new_dimension","reader","intern")]
        self.both(d,xs,"invalid","mapping_conflict")
        self.both(d,list(reversed(xs)),"invalid","mapping_conflict")

    def test_two_values_of_new_dimension_are_representable(self):
        d=data([("language","ja"),("language","en")],"新增语言字段，日语和英语分别处理。")
        xs=[item("language",x,"new_dimension","language",x,"新增语言字段") for x in ("ja","en")]
        r=self.both(d,xs,"candidate")
        self.assertEqual(r["spec"]["manuals"]["language"]["values"],{"ja":[],"en":[]})

    def test_uncertain_pair_can_be_incidentally_mapped_but_status_blocks(self):
        d=data([("reader","operator"),("reader","supervisor")])
        xs=[item("reader","operator","dimension_alias","audience","operator"),
            item("reader","supervisor","uncertain")]
        r=self.both(d,xs,"uncertain")
        self.assertEqual(r["uncertain"],[["manuals","reader","supervisor"]])
        # A dimension alias changes the whole dimension, not just the pair.
        # Therefore committing only the apparently certain subset is unsafe.
        self.assertEqual(ScopeVocabulary(r["spec"]).normalize("manuals",{"reader":"supervisor"}),{"audience":"supervisor"})

    def test_combined_new_dimension_alias_and_new_value_is_not_expressible(self):
        d=data([("reader","intern")],"阅读对象是受众字段，新增实习生。")
        handles,targets=compact._catalog(d)
        self.assertEqual(targets,{})
        self.assertEqual(handles["p1"]["new_kind"],"new_dimension")
        x=item("reader","intern","dimension_alias","audience","intern")
        a,code=v1._decode_diagnostic(response(v1.NAME,[x]),d)
        self.assertEqual((a["status"],code),("invalid","canonical_relation"))
        # Uncertainty is safe. No invented intermediate alias is supported.
        self.both(d,[item("reader","intern","uncertain")],"uncertain")

class MultiPairApplicationBoundaries(unittest.TestCase):
    open=fixture.DiscoveryTests.open
    admit=fixture.DiscoveryTests.admit
    infer=fixture.DiscoveryTests.infer
    unknown=fixture.DiscoveryTests.unknown
    discover=fixture.DiscoveryTests.discover
    preview=fixture.DiscoveryTests.preview
    apply=fixture.DiscoveryTests.apply
    def setUp(self):fixture.DiscoveryTests.setUp(self)

    def test_partial_uncertainty_blocks_whole_impact(self):
        s=self.unknown((("recipient","audit"),("audience","staff")),
            "收件人指受众，工作人员类别还未确定。")
        xs=[fixture.item(),fixture.item("audience","staff","uncertain","","","")]
        self.assertEqual(self.discover(s,xs)["status"],"uncertain")
        before=self.v.read(authorize=fixture.yes)
        with self.assertRaises(Conflict):self.d.impact_preview(s,reviewer="fixture",evidence="部分明确",authorize=fixture.yes)
        self.assertEqual(self.v.read(authorize=fixture.yes),before)
        self.assertEqual(self.cap.get(self.target)["revision"],1)

    def test_combination_conflict_after_valid_alias_extension(self):
        s=self.unknown((("recipient","audit"),("audience","ordinary")),
            "收件人指受众，但提案同时包含两个不相同受众。")
        self.assertEqual(self.discover(s,[fixture.item()])["status"],"candidate")
        p=self.d.impact_preview(s,reviewer="fixture",evidence="仅批准字段同义关系",authorize=fixture.yes)
        r=self.d.commit_impact(s,p,p["review_digest"],approved=True,authorize=fixture.yes)
        self.assertEqual(r["snapshot"]["revision"],2)
        # Vocabulary extension is valid on its own. The originating claim is
        # contradictory only after normalizing its entire scope.
        p=self.preview(s)
        self.assertEqual([b["code"] for b in p["vocabulary_review"]["hard_blocks"]],["unmapped_claim_scope"])
        with self.assertRaises(Conflict):self.apply(s,p)
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        self.assertEqual(self.v.read(authorize=fixture.yes)["snapshot"]["revision"],2)

    def test_known_pair_combination_conflict_does_not_trigger_discovery(self):
        # Known dimension alias and canonical dimension, contradictory values.
        spec=deepcopy(self.v.read(authorize=fixture.yes)["snapshot"]["spec"])
        spec["reports"]["audience"]["aliases"]=["recipient"]
        q=self.v.preview(spec,reviewer="fixture",evidence="明确同义",authorize=fixture.yes)
        self.v.commit(q,q["review_digest"],approved=True,authorize=fixture.yes)
        s=self.unknown((("recipient","audit"),("audience","ordinary")))
        p=self.preview(s)
        self.assertEqual([b["code"] for b in p["vocabulary_review"]["hard_blocks"]],["unmapped_claim_scope"])
        with self.assertRaises(Conflict):self.d.infer(s,lambda p:self.fail("unexpected discovery"),authorize=fixture.yes)
        with self.assertRaises(Conflict):self.apply(s,p)
        self.assertEqual(self.cap.get(self.target)["revision"],1)

if __name__=="__main__":unittest.main()
