import unittest

from synora.context_budget import plan_context


class ContextBudgetTest(unittest.TestCase):
    def test_stable_prefix_and_recent_suffix(self):
        prefix = [{"role": "system", "content": "base"}]
        history = [("old", "answer"), ("new", "reply")]
        a = plan_context(prefix=prefix, context=[{"role": "system", "content": "x"}],
                         recent=history, prompt="?", budget=14)
        b = plan_context(prefix=prefix, context=[{"role": "system", "content": "y"}],
                         recent=history, prompt="!", budget=14)
        self.assertEqual(a.prefix_digest, b.prefix_digest)
        self.assertEqual(a.messages[0], prefix[0])
        self.assertEqual([m["content"] for m in a.messages], ["base", "x", "new", "reply", "?"])
        self.assertEqual((a.retained_turns, a.omitted_turns, a.units), (1, 1, 14))
        self.assertEqual(a.unit_name, "characters")

    def test_required_context_never_truncated(self):
        with self.assertRaisesRegex(ValueError, "required context exceeds budget"):
            plan_context(prefix=[{"role": "system", "content": "rules"}], prompt="question", budget=10)

    def test_no_noncontiguous_history(self):
        result = plan_context(recent=[("a", "b"), ("long", "answer")], prompt="?", budget=4)
        self.assertEqual(result.messages, [{"role": "user", "content": "?"}])
        self.assertEqual(result.omitted_turns, 2)

    def test_custom_measure_includes_message_framing(self):
        def measure(messages):
            return sum(len(m["content"]) + 2 for m in messages)
        result = plan_context(recent=[("a", "b")], prompt="?", budget=8,
                              measure=measure, unit_name="synthetic_units")
        self.assertEqual(result.units, 3)
        self.assertEqual(result.retained_turns, 0)
        self.assertEqual(result.unit_name, "synthetic_units")
        with self.assertRaises(ValueError):
            plan_context(prompt="?", budget=10, measure=measure)

    def test_validation_and_no_caller_mutation(self):
        prefix = [{"role": "system", "content": "original"}]
        result = plan_context(prefix=prefix, prompt="?", budget=20)
        result.messages[0]["content"] = "changed"
        self.assertEqual(prefix[0]["content"], "original")
        with self.assertRaises(ValueError):
            plan_context(prompt="?", budget=10, recent=[("incomplete",)])
        with self.assertRaises(ValueError):
            plan_context(prompt="?", budget=10, measure=lambda _: True, unit_name="test")


    def test_volatile_tail_keeps_history_order_and_budget(self):
        prefix = [{"role": "system", "content": "base"}]
        tail = [{"role": "user", "content": "state"}]
        a = plan_context(prefix=prefix, recent=[("old", "answer"), ("new", "reply")],
                         tail=tail, prompt="?", budget=18)
        self.assertEqual([m["content"] for m in a.messages],
                         ["base", "new", "reply", "state", "?"])
        self.assertEqual((a.retained_turns, a.omitted_turns, a.units), (1, 1, 18))
        with self.assertRaisesRegex(ValueError, "required context exceeds budget"):
            plan_context(prefix=prefix, tail=tail, prompt="?", budget=9)

if __name__ == "__main__":
    unittest.main()
