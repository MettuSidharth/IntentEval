import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from intenteval.__main__ import main
from intenteval.core import evaluate, load_jsonl, strict_json, validate_changes

DATA = Path(__file__).resolve().parents[1] / "data"


def payload(*changes):
    return {"changes": list(changes)}


def change(field, operation, value):
    return {"field": field, "operation": operation, "value": value}


def pred(id_, answer):
    return {id_: {"id": id_, "response": json.dumps(answer)}}


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.labels = load_jsonl(DATA / "labels.jsonl")

    def test_demo_a_metrics(self):
        result = evaluate(self.labels, load_jsonl(DATA / "baseline_a.jsonl"))
        self.assertEqual(result["summary"]["cases"], 12)
        self.assertEqual(result["summary"]["parse_pass"], 11)
        self.assertEqual(result["summary"]["schema_pass"], 10)
        self.assertEqual(result["summary"]["semantic_pass"], 6)
        self.assertEqual(result["summary"]["semantic_accuracy"], 0.5)

    def test_demo_b_metrics(self):
        result = evaluate(self.labels, load_jsonl(DATA / "baseline_b.jsonl"))
        self.assertEqual(result["summary"]["parse_rate"], 1)
        self.assertEqual(result["summary"]["schema_rate"], 1)
        self.assertEqual(result["summary"]["semantic_accuracy"], 0.75)
        self.assertEqual(result["by_category"]["preference"]["semantic_pass"], 3)

    def test_valid_json_can_be_wrong(self):
        one_label = {"02": self.labels["02"]}
        result = evaluate(one_label, pred("02", payload()))
        case = result["cases"][0]
        self.assertTrue(case["parse_ok"])
        self.assertTrue(case["schema_ok"])
        self.assertFalse(case["semantic_ok"])
        self.assertEqual(case["errors"][0]["type"], "missing_change")

    def test_wrong_operation_not_accepted(self):
        result = evaluate({"02": self.labels["02"]},
                          pred("02", payload(change("budget", "set", 20500))))
        self.assertEqual(result["cases"][0]["errors"][0]["type"], "incorrect_change")

    def test_no_change_must_not_mutate_preference(self):
        result = evaluate({"12": self.labels["12"]},
                          pred("12", payload(change("preference", "remove", "new laptop"))))
        self.assertEqual(result["cases"][0]["errors"][0]["type"], "unexpected_change")

    def test_name_normalization_and_order_independent(self):
        result = evaluate({"06": self.labels["06"]}, pred("06", payload(
            change("preference", "set", " REFURBISHED  Laptop "),
            change("usage", "set", "ONLINE classes"),
        )))
        self.assertTrue(result["cases"][0]["semantic_ok"])

    def test_missing_prediction_is_in_denominator(self):
        result = evaluate({"01": self.labels["01"], "02": self.labels["02"]},
                          pred("01", payload(change("budget", "set", 18000))))
        self.assertEqual(result["summary"]["semantic_accuracy"], 0.5)
        self.assertEqual(result["cases"][1]["errors"][0]["type"], "missing_prediction")

    def test_unexpected_ids_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "unexpected prediction IDs"):
            evaluate(self.labels, pred("bad-id", payload()))

    def test_bad_label_rejected(self):
        with self.assertRaisesRegex(ValueError, "invalid ground truth"):
            evaluate({"x": {"id":"x", "category":"bad", "expected": {}}}, {})

    def test_valid_json_wrong_schema(self):
        label = {"01": self.labels["01"]}
        case = evaluate(label, pred("01", ["changes", "not object"]))["cases"][0]
        self.assertTrue(case["parse_ok"])
        self.assertFalse(case["schema_ok"])
        self.assertEqual(case["errors"][0]["type"], "schema_error")

    def test_invalid_prediction_envelope_is_reported(self):
        result = evaluate({"01": self.labels["01"]}, {"01": {"response": 42}})
        self.assertEqual(result["cases"][0]["errors"][0]["type"],
                         "invalid_prediction_envelope")


class ParserTests(unittest.TestCase):
    def test_duplicate_json_key_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            strict_json('{"changes":[],"changes":[]}')

    def test_nonstandard_numbers_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "nonstandard"):
            strict_json('{"changes": NaN}')

    def test_duplicate_operation_field_is_rejected(self):
        _, reason = validate_changes(payload(change("budget","set",1),
                                             change("budget","tentative",2)))
        self.assertIn("multiple changes", reason)

    def test_boolean_float_zero_negative_budget_rejected(self):
        for value in (True, 25.5, 0, -20):
            with self.subTest(value=value):
                _, error = validate_changes(payload(change("budget","set",value)))
                self.assertIn("positive integer", error)

    def test_invalid_operation_type_is_rejected(self):
        _, error = validate_changes(payload(change("usage", [], "office")))
        self.assertIn("invalid operation type", error)

    def test_duplicate_id_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "dup.jsonl"
            path.write_text('{"id":"x"}\n{"id":"x"}\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate ID x"):
                load_jsonl(path)


class CLITests(unittest.TestCase):
    def test_demo_writes_report_and_labels_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "demo.json"
            out = io.StringIO()
            with redirect_stdout(out):
                code = main(["demo", "--report", str(path)])
            self.assertEqual(code, 0)
            self.assertIn("not measured LLM runs", out.getvalue())
            result = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(result["results"][1]["summary"]["semantic_pass"], 9)
            self.assertIn("synthetic", result["source"])

    def test_evaluate_one_file(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["evaluate", "--labels", str(DATA/"labels.jsonl"),
                         "--predictions", str(DATA/"baseline_a.jsonl")])
        self.assertEqual(code, 0)
        self.assertIn("50.0%", out.getvalue())
        self.assertNotIn("percentage points", out.getvalue())

    def test_invalid_path_fails_with_message(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(["evaluate", "--labels", "does-not-exist.jsonl",
                         "--predictions", str(DATA/"baseline_a.jsonl")])
        self.assertEqual(code, 2)
        self.assertIn("Error:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
