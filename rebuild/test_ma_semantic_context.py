"""MA direct-context and feedback weighting regression tests; no model download."""
import unittest
from unittest.mock import patch

from rebuild import ma_unified, ma_learning


class SemanticContextTests(unittest.TestCase):
    def setUp(self):
        self.item = dict(ref="t:user", turn="t", role="user", digest="digest")
        self.report = dict(gate_accepted=True, semantic_context_eligible=True,
                           conflict="unknown", sufficient=False)
        self.proposal = dict(owner="owner", request="request",
                             diagnostics=self.report, candidates=[self.item])
        self.messages = [{"role": "system", "content": "base"},
                         {"role": "user", "content": "继续那个项目"}]
        self.route = dict(mode="auto", route="A", kind="direct")
        self.quote = "我之前采用了方案甲。"
        self.excerpt = dict(source="ma:t:user", role="user", quote=self.quote)
        self.preview = self.enterContext(patch.object(ma_unified.ma_advisor, "previews",
                                                      return_value=[self.excerpt]))
        self.source = self.enterContext(patch.object(ma_unified.ma_advisor, "_source",
                                                     return_value=self.quote))

    def project(self, **overrides):
        return ma_unified.semantic_projection(
            None, "owner", "request", self.proposal, self.messages,
            {**self.route, **overrides})

    def test_direct_route_context_not_certificate(self):
        messages, item = self.project()
        self.assertEqual(item, self.item)
        self.assertEqual(messages[-1], self.messages[-1])
        self.assertIn(self.quote, messages[-2]["content"])
        self.assertIn("historical_dialogue_not_verified_fact", messages[-2]["content"])
        self.assertFalse(self.report["sufficient"])

    def test_no_route_override(self):
        for route, kind in (("B", "preflight"), ("C", "postjudge")):
            self.assertIsNone(self.project(route=route, kind=kind))
        self.assertIsNone(self.project(mode="manual"))
        self.assertIsNone(ma_unified.semantic_projection(
            None, "owner", "request", self.proposal, self.messages, self.route, web=True))

    def test_rejected_conflicting_and_duplicate_evidence(self):
        self.report["gate_accepted"] = False
        self.assertIsNone(self.project())
        self.report["gate_accepted"] = True
        self.report["conflict"] = "explicit_correction"
        self.assertIsNone(self.project())
        self.report["conflict"] = "unknown"
        self.messages.insert(1, {"role": "user", "content": self.quote})
        self.assertIsNone(self.project())

    def test_missing_source_and_budget(self):
        self.source.return_value = None
        self.assertIsNone(self.project())
        self.source.return_value = self.quote
        self.preview.return_value = []
        self.assertIsNone(self.project())
        self.preview.return_value = [self.excerpt]
        with patch("rebuild.layers.BUDGET", 1):
            self.assertIsNone(self.project())


class FeedbackWeightTests(unittest.TestCase):
    def test_ordinary_rating_weaker_than_teacher(self):
        import numpy as np
        class Encoder:
            def encode(self, *args, **kw):
                return np.array([[1., 0.]])
        common = dict(reward=1, age_turns=0, prompt="context")
        teacher = ma_learning.fact_weights([{**common, "source":"teacher"}], "context", Encoder(), True)
        manual = ma_learning.fact_weights([{**common, "source":"relevance"}], "context", Encoder(), True)
        self.assertEqual(teacher[0], manual[0])
        self.assertGreater(teacher[1], manual[1])
        self.assertGreater(manual[1], 1.)
        common["reward"] = -1
        teacher = ma_learning.fact_weights([{**common, "source":"teacher"}], "context", Encoder(), True)
        manual = ma_learning.fact_weights([{**common, "source":"relevance"}], "context", Encoder(), True)
        self.assertLess(teacher[1], manual[1])
        self.assertLess(manual[1], 1.)


if __name__ == "__main__":
    unittest.main()
