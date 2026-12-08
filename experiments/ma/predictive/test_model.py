import pickle
import unittest

from .model import ResearchMA
from .reversal import intervention, record_pair


def network():
    m = ResearchMA(half_life=4)
    m.observe("old", "风铃", now=0)
    m.observe("other", "木勺", now=0)
    for day in (1, 2, 3):
        record_pair(m, day, "a", "雨棚", "风铃")
        record_pair(m, day, "b", "眼镜", "木勺")
    return m


class PredictionTests(unittest.TestCase):
    def test_reading_and_using_do_not_train(self):
        m = network()
        silent = network()
        before = pickle.dumps(m)
        for query in ["雨棚", "眼镜", "不存在"] * 20:
            # Consumer receives a ref. Reading that text does not add evidence.
            for row in m.activate(query, now=3):
                self.assertIn(row["ref"], m.history)
        self.assertEqual(pickle.dumps(m), before)
        for q in ("雨棚", "木勺", "不存在"):
            self.assertEqual(m.activate(q, now=7), silent.activate(q, now=7))

    def test_duplicate_replay_and_invalid_edge_are_atomic(self):
        m = network()
        before = pickle.dumps(m)
        m.observe("1/a/next", "风铃", now=1, previous="1/a")
        for kwargs in (dict(ref="1/a/next", text="木勺", now=1, previous="1/a"),
                       dict(ref="late", text="木勺", now=1),
                       dict(ref="dangling", text="木勺", now=4, previous="missing")):
            with self.assertRaises((KeyError, ValueError)):
                m.observe(**kwargs)
        self.assertEqual(pickle.dumps(m), before)

    def test_directions_are_learned_from_linked_observations(self):
        m = network()
        targets = {"old", "other"}
        self.assertEqual(m.activate("雨棚", eligible=targets, hops=0, now=3), [])
        self.assertEqual([r["ref"] for r in m.activate(
            "雨棚", eligible=targets, hops=1, now=3)], ["old"])
        self.assertEqual(m.activate("风铃", eligible={"1/a"}, hops=2, now=3), [])
        isolated = ResearchMA()
        for key, word in (("x", "雨棚"), ("y", "风铃")):
            isolated.observe(key, word)
        self.assertEqual(isolated.activate("雨棚", eligible={"y"}), [])

    def test_one_outcome_background_explains_the_only_continuation(self):
        m = ResearchMA()
        m.observe("oddity", "风铃")
        record_pair(m, 0, "a", "雨棚", "风铃")
        self.assertEqual(m.activate("雨棚", eligible={"oddity"}), [])
        self.assertTrue(m.activate("雨棚", eligible={"oddity"}, association="conditional"))

    def test_two_edges_and_deletion_of_evidence(self):
        for with_bridge in (False, True):
            m = ResearchMA()
            m.observe("target", "风铃")
            record_pair(m, 0, "first", "雨棚", "围巾")
            if with_bridge:
                record_pair(m, 0, "second", "围巾", "风铃")
            record_pair(m, 0, "null", "眼镜", "木勺")
            args = dict(eligible={"target"})
            self.assertEqual(m.activate("雨棚", hops=1, **args), [])
            self.assertEqual(bool(m.activate("雨棚", hops=2, **args)), with_bridge)

    def test_decay_and_relearning_leave_both_texts_available(self):
        fast, slow = intervention(4), intervention(None)
        self.assertLess(fast["first_new_win_after_switch"], slow["first_new_win_after_switch"])
        self.assertLess(fast["after_40_silent_days"].get("new", 0),
                        fast["daily_scores"][-1]["new"])
        self.assertEqual(fast["direct_recall_after_silence"], ["old"])

    def test_exact_independence_has_no_positive_roundoff_edge(self):
        m = ResearchMA()
        m.observe("target", "风铃")
        for i in range(44):
            source = "雨棚" if i < 30 else "眼镜"
            result = "风铃" if i < 15 or 30 <= i < 37 else "木勺"
            record_pair(m, 0, str(i), source, result)
        self.assertEqual(m.activate("雨棚", eligible={"target"}), [])

    def test_incomplete_competition_is_reported(self):
        m = ResearchMA(competition=.999)
        for ref in ("a", "b"):
            m.observe(ref, "风铃")
        with self.assertRaises(ArithmeticError):
            m.activate("风铃")

    def test_competition_is_symmetric_for_identical_candidates(self):
        m = ResearchMA()
        for ref in ("a", "b"):
            m.observe(ref, "雨棚 风铃")
        raw = m.activate("风铃", inhibit=False)
        competed = m.activate("风铃", inhibit=True)
        self.assertEqual([r["ref"] for r in competed], ["a", "b"])
        self.assertAlmostEqual(competed[0]["score"], competed[1]["score"])
        self.assertLess(competed[0]["score"], raw[0]["score"])
        self.assertEqual(m.activate("陌生"), [])


if __name__ == "__main__":
    unittest.main()
