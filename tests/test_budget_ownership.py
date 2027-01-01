"""Targeted fictional ownership regressions, not a general NLP benchmark."""
import unittest

from intenteval.web_demo import compare


class BudgetOwnership(unittest.TestCase):
    before = {"budget": 24500, "preference": "portable projector", "usage": "meetings"}

    def predict(self, utterance):
        return compare({"utterance": utterance, "before": self.before})["results"][1]

    def test_other_and_mixed_ownership_holds_all_state(self):
        for utterance in (
            "My friend's budget is 30k.",
            "My brother’s budget is 30k.",
            "My sister's spending limit is INR 30,000.",
            "His budget is 30k.",
            "Set her budget to 30k.",
            "Their budget is 30k.",
            "Someone else's budget is 30k.",
            "My colleague's budget is 30k and I prefer a monitor.",
            "My brother's budget is 30k; actually my budget is 35k.",
            "My budget is 30k; her budget is 35k.",
        ):
            with self.subTest(utterance=utterance):
                result = self.predict(utterance)
                self.assertEqual(result["proposal"]["decision"], "clarify")
                self.assertEqual(result["proposal"]["changes"], [])
                self.assertEqual(result["state_after"], self.before)

    def test_own_budget_and_gift_recipient_remain_supported(self):
        for utterance, expected in (
            ("My budget is 30k.", 30000),
            ("Set the budget to INR 30,000.", 30000),
            ("Increase my budget by 2000.", 26500),
            ("I'm shopping for my brother; set my budget to 30k.", 30000),
            ("Set my budget to 30k for my brother.", 30000),
            ("Not 20k, actually set my budget to 30k.", 30000),
        ):
            with self.subTest(utterance=utterance):
                result = self.predict(utterance)
                self.assertEqual(result["proposal"]["decision"], "apply")
                self.assertEqual(result["state_after"]["budget"], expected)
                self.assertEqual(result["state_after"]["preference"], self.before["preference"])


if __name__ == "__main__":
    unittest.main()
