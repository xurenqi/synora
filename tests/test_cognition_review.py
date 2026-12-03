import copy
import json
import unittest
from pathlib import Path
from evals.cognition_review import (CRITERIA,aggregate,prepare,read_json,
    review_template,validate)

class CognitionReviewTests(unittest.TestCase):
    def setUp(self):
        self.suite=read_json(Path(__file__).resolve().parents[1]/"evals"/"cognition_quality_v1.json")
        self.review=review_template(self.suite)
        self.review.update(run_id="fixture-run",candidate="synthetic-only",reviewer="fixture")
    def test_reference_not_in_prepared_input(self):
        p=prepare(self.suite)
        self.assertEqual(len(p["cases"]),18)
        self.assertEqual(p["suite_sha256"],self.review["suite_sha256"])
        self.assertTrue(all(set(c)=={"id","at","state","message","retrieval_query"} for c in p["cases"]))
        for c in p["cases"]:
            self.assertNotIn("reference",c)
            self.assertNotIn("category",c)
        self.assertEqual({k for c in self.suite["cases"] for k in c["reference"]["criteria"]},set(CRITERIA))
    def test_unknown_not_pass_and_complete_denominators(self):
        r=aggregate(self.suite,self.review)
        self.assertEqual(r["decision"],{"pass":0,"fail":0,"unknown":18,"total":18})
        self.assertEqual(r["cases_total"],r["decision"])
        self.assertEqual(sum(v["total"] for v in r["criteria"].values()),
            sum(len(c["reference"]["criteria"]) for c in self.suite["cases"]))
        self.assertEqual(r["retrieval"]["total"],sum(c["retrieval"] is not None for c in self.suite["cases"]))
    def test_decision_and_feedback_separate(self):
        r=self.review["cases"][1];r.update(decision="yes",feedback="no_change",evidence="synthetic receipt")
        result=aggregate(self.suite,self.review)
        self.assertEqual(result["cases"][1]["decision"],"fail")
        self.assertEqual(result["cases"][1]["feedback"],"pass")
        self.assertEqual(result["cases"][1]["status"],"fail")
        r.update(decision="no",feedback="not_run")
        result=aggregate(self.suite,self.review)
        self.assertEqual(result["cases"][1]["decision"],"pass")
        self.assertEqual(result["cases"][1]["feedback"],"pass")
        self.assertEqual(result["cases"][1]["status"],"unknown")
    def test_ambiguous_decision_does_not_prove_semantics(self):
        r=self.review["cases"][6];r.update(decision="yes",feedback="applied",evidence="fixture")
        result=aggregate(self.suite,self.review)
        self.assertEqual(result["cases"][6]["decision"],"pass")
        self.assertEqual(result["cases"][6]["feedback"],"pass")
        self.assertEqual(result["cases"][6]["status"],"unknown")
        r["checks"]["grounding"]={"status":"fail","note":"claim presented as independently verified"}
        self.assertEqual(aggregate(self.suite,self.review)["cases"][6]["status"],"fail")
    def test_missing_and_invalid_are_not_no(self):
        r=self.review["cases"][8]
        for d in ("missing","invalid","error"):
            r.update(decision=d,feedback="not_run",evidence="fixture")
            actual=aggregate(self.suite,self.review)["cases"][8]
            self.assertEqual((actual["decision"],actual["feedback"]),("fail","fail"))
    def test_require_notes_exact_coverage_and_fingerprint(self):
        for mutator in (
            lambda r:r["cases"].pop(),
            lambda r:r["cases"].append(r["cases"][0]),
            lambda r:r.update(suite_sha256="0"*64),
            lambda r:r["cases"][0]["checks"].pop("scope"),
            lambda r:r["cases"][0]["checks"]["scope"].update(status="pass"),
            lambda r:r["cases"][0].update(decision="yes"),
        ):
            review=copy.deepcopy(self.review);mutator(review)
            with self.assertRaises(ValueError):aggregate(self.suite,review)
    def test_fixture_perfect_review_is_aggregator_test_only(self):
        for c,r in zip(self.suite["cases"],self.review["cases"]):
            d=c["reference"]["decision"]
            r.update(decision="no" if d=="either" else d,
                feedback="applied" if d=="yes" else "not_run",evidence="fabricated harness unit test")
            for cell in r["checks"].values():cell.update(status="pass",note="synthetic grader unit test")
            if r["retrieval"] is not None:r["retrieval"].update(status="pass",note="synthetic grader unit test")
        self.assertEqual(aggregate(self.suite,self.review)["cases_total"],{"pass":18,"fail":0,"unknown":0,"total":18})
    def test_inconsistent_reference_rejected(self):
        s=copy.deepcopy(self.suite);s["cases"][0]["reference"]["feedback"]="no_change"
        with self.assertRaises(ValueError):validate(s)
