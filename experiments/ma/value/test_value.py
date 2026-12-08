import unittest

from .evaluate import at_k, ratings
from .run import read, rotate_edges
from .signal import Archive, ranked


class ValueTests(unittest.TestCase):
    def setUp(self):
        self.history = read("history.json")
        self.archive = Archive(self.history)

    def test_mask_only_changes_value_of_a_fully_known_target(self):
        q, target = self.history[0][2], self.history[1][2]
        scores, _ = self.archive.signals(q, target)
        self.assertGreater(scores["activation"]["e02"], 0)
        self.assertEqual(scores["gain"]["e02"], 0)
        self.assertNotIn("e02", ranked(scores["gain"]))

    def test_no_evidence_and_no_persistent_query_state(self):
        self.assertEqual(self.archive.signals("xyzabc", "")[0]["gain"], {})
        before = self.archive.signals("蓝布袋", "唱机")
        self.archive.signals("花店", "蒸笼")
        self.assertEqual(before, self.archive.signals("蓝布袋", "唱机"))

    def test_null_forecast_and_rotation_preserve_marginals(self):
        self.assertAlmostEqual(sum(self.archive.null.values()), 1)
        rotated = Archive(rotate_edges(self.history))
        self.assertEqual(rotated.words, self.archive.words)
        self.assertEqual(sorted(map(len, rotated.children.values())),
                         sorted(map(len, self.archive.children.values())))
        self.assertNotEqual(rotated.children, self.archive.children)
        self.assertAlmostEqual(sum(rotated.null.values()), 1)

    def test_metrics_credit_multiple_targets_and_charge_empty_slots(self):
        labels = {"a": ("a", 2, 0), "b": ("s", 1, 0), "c": ("s", 0, 1)}
        scores = at_k(["a", "b"], labels, 3)
        self.assertEqual(scores["ndcg"], 1)
        self.assertEqual(scores["value_per_slot"], 1)
        self.assertAlmostEqual(scores["empty_slots"], 1 / 3)
        self.assertEqual(at_k(["c"], labels, 1)["any_harm"], 1)
        self.assertIsNone(at_k([], {}, 3)["ndcg"])

    def test_both_raters_cover_the_same_open_archive(self):
        queries = {q for q, _, _ in read("queries.json")}
        for judge in ("a", "b"):
            raw = read(f"labels_{judge}.json")
            rows = ratings(raw)
            self.assertEqual(queries, set(rows))
            for q, labels in rows.items():
                self.assertEqual(len(raw[q]), len(labels))
                self.assertTrue(labels.keys() <= self.archive.words.keys())
                for rel, val, harm in labels.values():
                    self.assertIn(rel, ("r", "s", "a"))
                    self.assertIn(val, (0, 1, 2))
                    self.assertIn(harm, (0, 1))
