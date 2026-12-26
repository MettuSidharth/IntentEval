"""Seeded challenge construction and reproducible predictor/fault evaluation."""
from __future__ import annotations
import hashlib
import json
import random
import statistics
import time
from collections import Counter
from pathlib import Path
from .core import evaluate, load_jsonl
from .rules import guarded, simple, state_guard

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261224


def c(field, operation, value):
    return {"field": field, "operation": operation, "value": value}


def gold(*changes, decision=None):
    return {"decision": decision or ("apply" if changes else "no_change"), "changes": list(changes)}


def seeded_labels(per_family: int = 40, seed: int = SEED) -> dict[str, dict]:
    """Variations within each scenario family; gold edits from scenario intent."""
    if not 1 <= per_family <= 10000:
        raise ValueError("per_family must be between 1 and 10000")
    rng = random.Random(seed)
    labels = {}
    products = ["wireless keyboard", "gaming display", "travel backpack", "blue headphones",
                "folding desk", "ceramic mug", "quiet fan", "portable projector"]
    uses = ["night classes", "remote meetings", "weekend hiking", "reading",
            "daily travel", "gaming", "studying", "drawing"]
    def row(family, index, text, before, expected, category, lang="en"):
        i = f"{family}-{index:04d}"
        labels[i] = {"id": i, "category": category, "family": family, "language": lang,
                     "before": before, "utterance": text, "expected": expected,
                     "source": "seeded synthetic scenario"}
    for i in range(per_family):
        old = rng.randrange(10000, 75000, 500)
        delta = rng.randrange(500, 4500, 500)
        new = old + delta
        prev, product = rng.sample(products, 2)
        usage = rng.choice(uses)
        base = {"budget": old, "preference": prev}
        row("absolute", i, f"Make the budget INR {new:,}.", base, gold(c("budget","set",new)), "budget")
        row("revision", i, f"Not {old:,}; actually set my budget to {new:,}.", base, gold(c("budget","set",new)), "revision")
        row("relative_up", i, f"Bump the budget by {delta:,} please.", base, gold(c("budget","increase_by",delta)), "revision")
        row("relative_down", i, f"Please cut the limit by {delta:,}.", base, gold(c("budget","decrease_by",delta)), "revision")
        row("absolute_to", i, f"Raise the cap to {new:,}.", base, gold(c("budget","set",new)), "revision")
        row("tentative", i, f"Possibly the budget might be {new:,}.", base, gold(c("budget","tentative",new)), "uncertainty")
        row("ambiguity_range", i, f"Budget is either {old:,} or {new:,}.", base, gold(decision="clarify"), "uncertainty")
        row("contradiction", i, f"Increase the limit by {delta:,} and decrease it by {delta:,}.", base, gold(decision="clarify"), "contradiction")
        row("cancel_budget", i, f"Set budget to {new:,}; never mind, forget that.", base, gold(), "cancellation")
        row("denial", i, f"Do not change my budget to {new:,}.", base, gold(), "cancellation")
        row("price_not_budget", i, f"How much does the {new:,} rupee item cost including tax?", base, gold(), "no_change")
        row("comparison", i, f"Compare the {old:,} and {new:,} rupee options.", base, gold(), "no_change")
        row("preference_replace", i, f"I now prefer {product}.", base, gold(c("preference","set",product)), "preference")
        row("preference_withdraw", i, f"Drop {prev}.", base, gold(c("preference","remove",prev)), "preference")
        row("unknown_remove", i, f"Remove {product}.", base, gold(decision="clarify"), "impossible")
        row("ambiguous_remove", i, "Remove that one.", base, gold(decision="clarify"), "uncertainty")
        row("no_base", i, f"Add {delta:,} extra to my budget.", {"preference":prev}, gold(decision="clarify"), "impossible")
        row("budget_negative", i, f"Lower budget by {old+delta:,}.", base, gold(decision="clarify"), "impossible")
        row("budget_too_large", i, f"Set my budget to {1000000 + old:,}.", base, gold(decision="clarify"), "impossible")
        row("budget_zero", i, "Make the budget 0 rupees.", base, gold(decision="clarify"), "impossible")
        row("fractional", i, f"Set my budget to {new}.25 rupees.", base, gold(decision="clarify"), "impossible")
        row("multi", i, f"Set my budget to {new:,}; I prefer {product}.", base,
            gold(c("budget","set",new),c("preference","set",product)), "multi_change")
        row("usage", i, f"I need it for {usage}.", base, gold(c("usage","set",usage)), "preference")
        row("usage_preference", i, f"I need it for {usage} and I prefer {product}.", base,
            gold(c("usage","set",usage),c("preference","set",product)), "multi_change")
        row("mixed_hindi", i, f"Budget ko {new//1000}k tak rakho.", base, gold(c("budget","set",(new//1000)*1000)), "mixed_language", "hi-en")
        row("mixed_telugu", i, f"బడ్జెట్ {delta} పెంచు please.", base, gold(c("budget","increase_by",delta)), "mixed_language", "te-en")
        row("mixed_hindi_cancel", i, f"Budget {new} change mat karo.", base, gold(), "mixed_language", "hi-en")
        row("mixed_telugu_tentative", i, f"బడ్జెట్ {new} కావచ్చు, confirm కాదు.", base, gold(c("budget","tentative",new)), "mixed_language", "te-en")
        row("unseen_words", i, f"A spending ceiling of {new:,} works for me.", base, gold(c("budget","set",new)), "unseen_paraphrase")
        row("unseen_withdraw", i, f"Please strike {prev} off my shortlist.", base, gold(c("preference","remove",prev)), "unseen_paraphrase")
    return labels


def write_labels(path: Path, labels: dict) -> str:
    raw = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
                  for row in labels.values()).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def run_predictor(predictor, labels: dict, name: str) -> dict:
    predictions, times = {}, []
    failures = Counter()
    false_state_changes = guard_blocked = 0
    for i, row in labels.items():
        start = time.perf_counter_ns()
        try:
            prediction = predictor(row["utterance"], dict(row.get("before", {})))
            raw = json.dumps(prediction, ensure_ascii=False, allow_nan=False)
        except Exception as exc:
            failures[type(exc).__name__] += 1
            raw = ""
            prediction = None
        times.append((time.perf_counter_ns() - start) / 1000)
        predictions[i] = {"id": i, "response": raw}
        if prediction is not None:
            state, error = state_guard(row.get("before", {}), prediction)
            if error:
                guard_blocked += 1
            if row["expected"]["decision"] in {"no_change","clarify"} and state != row.get("before", {}):
                false_state_changes += 1
    results = evaluate(labels, predictions)
    sorted_times = sorted(times)
    return {"name": name, **results, "predictor_exceptions": dict(failures),
            "guard_blocked": guard_blocked,
            "state_changes_on_protected_cases_after_guard": false_state_changes,
            "latency_us": {"median": round(statistics.median(times), 2),
                           "p95": round(sorted_times[max(0, (95*len(times)+99)//100-1)], 2),
                           "max": round(max(times), 2)}}


def fault_injection() -> dict:
    """Check evaluator catches errors even when predictors emit valid JSON."""
    bad = [
        ("missing", None, "missing_prediction"),
        ("wrong_envelope", {"response": 7}, "invalid_prediction_envelope"),
        ("empty", {"response": ""}, "parse_error"),
        ("truncated", {"response": '{"changes":['}, "parse_error"),
        ("duplicate_key", {"response": '{"changes":[],"changes":[]}'}, "parse_error"),
        ("nonstandard", {"response": '{"changes": NaN}'}, "parse_error"),
        ("nested_excess", {"response": "["*2000 + "0" + "]"*2000}, "parse_error"),
        ("oversize", {"response": " "*65537}, "oversize_response"),
        ("markdown", {"response": chr(96)*3 + 'json\n{"changes":[]}\n' + chr(96)*3}, "parse_error"),
        ("array_root", {"response": "[]"}, "schema_error"),
        ("numeric_type", {"response": '{"changes":[{"field":"budget","operation":"set","value":true}]}'}, "schema_error"),
        ("unknown_field", {"response": '{"changes":[{"field":"refund","operation":"set","value":100}]}'}, "schema_error"),
        ("duplicate_field", {"response": '{"changes":[{"field":"budget","operation":"set","value":100},{"field":"budget","operation":"set","value":200}]}'}, "schema_error"),
        ("clarify_with_change", {"response": '{"decision":"clarify","changes":[{"field":"budget","operation":"set","value":100}]}'}, "schema_error"),
        ("wrong_but_valid", {"response": '{"changes":[{"field":"budget","operation":"set","value":100}]}'}, "unexpected_change"),
    ]
    rows, guesses = {}, {}
    for key, prediction, error in bad:
        rows[key] = {"id": key, "category": error, "expected": gold()}
        if prediction is not None:
            guesses[key] = prediction
    report = evaluate(rows, guesses)
    observed = {row["id"]: row["errors"][0]["type"] if row["errors"] else "none"
                for row in report["cases"]}
    return {"expected_detections": len(bad),
            "correct_detections": sum(observed[key] == error for key, _, error in bad),
            "cases": [{"id": key, "expected_error": error, "actual_error": observed[key]} for key, _, error in bad]}


def benchmark(labels: dict) -> list[dict]:
    return [run_predictor(simple, labels, "naive keyword extractor"),
            run_predictor(guarded, labels, "state-aware guarded rule extractor")]


def report_benchmark(per_family: int = 40, seed: int = SEED) -> dict:
    generated = seeded_labels(per_family=per_family, seed=seed)
    source_rows = load_jsonl(ROOT / "data/abcd_negative_sample.jsonl")
    return {"seed": seed, "synthetic_cases": len(generated),
            "note": "Actual local rule-based predictions on seeded synthetic test families. Not LLM performance.",
            "synthetic": benchmark(generated),
            "public_negative_control": benchmark(source_rows),
            "heldout": benchmark(load_jsonl(ROOT / "data/holdout_challenge.jsonl")),
            "fault_injection": fault_injection()}
