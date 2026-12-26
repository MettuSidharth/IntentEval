import copy
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from intenteval.__main__ import main
from intenteval.challenge import SEED, benchmark, fault_injection, seeded_labels
from intenteval.core import evaluate, load_jsonl, strict_json
from intenteval.rules import guarded, simple, state_guard, change, response


class StressTests(unittest.TestCase):
    def test_generator_reproducible_and_unique_ids(self):
        a = seeded_labels(2,SEED)
        self.assertEqual(len(a),60)
        self.assertEqual(a,seeded_labels(2,SEED))
        self.assertNotEqual(a,seeded_labels(2,SEED+1))
        self.assertEqual(len({row["family"] for row in a.values()}),30)
        self.assertTrue({row["language"] for row in a.values()} >= {"en","hi-en","te-en"})

    def test_relative_without_base_abstains(self):
        self.assertEqual(guarded("Add 2,000 extra to my budget.",{}),response([], "clarify"))

    def test_fractional_budget_abstains(self):
        self.assertEqual(guarded("Set my budget to 22000.25 rupees.",{}),response([], "clarify"))

    def test_cancel_precedes_update(self):
        self.assertEqual(guarded("Set budget to 25000; never mind",{"budget":17000}),response([]))

    def test_mixed_telugu_relative(self):
        self.assertEqual(guarded("బడ్జెట్ 500 పెంచు please.",{"budget":2000}),response([change("budget","increase_by",500)]))

    def test_guard_is_atomic(self):
        before = {"budget":1000,"preference":"headphones"}
        orig = copy.deepcopy(before)
        out,error = state_guard(before,response([change("usage","set","study"),change("budget","decrease_by",1500)]))
        self.assertIsNotNone(error)
        self.assertEqual(out,orig)
        self.assertEqual(before,orig)

    def test_tentative_not_confirmed(self):
        state,error = state_guard({"budget":1000},response([change("budget","tentative",1500)]))
        self.assertIsNone(error)
        self.assertEqual(state,{"budget":1000,"tentative_budget":1500})

    def test_guard_does_not_remove_unrelated_preference(self):
        state,error = state_guard({"preference":"headphones"},response([change("preference","remove","keyboard")]))
        self.assertIsNotNone(error)
        self.assertEqual(state,{"preference":"headphones"})

    def test_decision_is_not_empty_no_change(self):
        labels={"x":{"id":"x","category":"uncertainty","expected":{"decision":"clarify","changes":[]}}}
        self.assertFalse(evaluate(labels,{"x":{"response":'{"changes":[]}'}})["cases"][0]["semantic_ok"])

    def test_injected_faults(self):
        report=fault_injection()
        self.assertEqual(report["correct_detections"],15)
        self.assertEqual(report["correct_detections"], report["expected_detections"])

    def test_depth_ignores_brackets_inside_strings(self):
        self.assertEqual(strict_json('{"label":"'+ "["*2000 +'"}')["label"], "["*2000)
        with self.assertRaisesRegex(ValueError, "nesting"):
            strict_json("["*102+"0"+"]"*102)

    def test_rule_comparison_uses_actual_predictors(self):
        a,b=benchmark(seeded_labels(1))
        self.assertEqual(a["summary"]["semantic_pass"],4)
        self.assertEqual(b["summary"]["semantic_pass"],28)
        self.assertEqual(b["summary"]["false_mutation_cases"],0)
        self.assertEqual(b["predictor_exceptions"],{})

    def test_separate_holdout_and_public_not_part_of_generator(self):
        data=Path(__file__).resolve().parents[1]/"data"
        keys=seeded_labels(1).keys()
        holdout=load_jsonl(data/"holdout_challenge.jsonl")
        public=load_jsonl(data/"abcd_negative_sample.jsonl")
        self.assertEqual(len(holdout),30)
        self.assertEqual(len(public),16)
        self.assertFalse(set(keys)&set(holdout))
        self.assertFalse(set(keys)&set(public))

    def test_cli_stress_small(self):
        out=io.StringIO()
        with redirect_stdout(out):
            result=main(["stress","--per-family","1"])
        self.assertEqual(result,0)
        self.assertIn("HELDOUT",out.getvalue())
        self.assertIn("Fault detections: 15/15",out.getvalue())


if __name__ == "__main__":
    unittest.main()
