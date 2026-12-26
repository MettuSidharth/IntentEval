"""Small, deterministic evaluator; no model or network required."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key: {key}")
        obj[key] = value
    return obj


def _reject_constant(value: str) -> None:
    raise ValueError(f"nonstandard JSON number: {value}")


def strict_json(text: str) -> Any:
    """Reject ambiguous duplicate keys and nonstandard NaN/Infinity."""
    depth, quoted, escaped = 0, False, False
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "[{":
            depth += 1
            if depth > 100:
                raise ValueError("JSON nesting exceeds 100 levels")
        elif char in "]}":
            depth -= 1
    try:
        return json.loads(text, object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
    except RecursionError as exc:
        raise ValueError("JSON nesting exceeds parser limit") from exc


def load_jsonl(path: Path) -> dict[str, dict[str, Any]]:
    """Index each JSONL envelope by ID, rejecting duplicate/missing IDs."""
    rows: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as file:
        for number, text in enumerate(file, 1):
            if not text.strip():
                continue
            try:
                row = strict_json(text)
            except ValueError as exc:
                raise ValueError(f"{path}:{number}: invalid envelope ({exc})") from exc
            if (not isinstance(row, dict) or not isinstance(row.get("id"), str)
                    or not row["id"].strip()):
                raise ValueError(f"{path}:{number}: nonempty string ID required")
            if row["id"] in rows:
                raise ValueError(f"{path}:{number}: duplicate ID {row['id']}")
            rows[row["id"]] = row
    if not rows:
        raise ValueError(f"{path}: empty JSONL file")
    return rows


def validate_changes(payload: Any) -> tuple[dict[str, tuple[str, Any]], str | None]:
    """One operation per field; values must meet the field-specific contract."""
    if not isinstance(payload, dict) or set(payload) not in ({"changes"}, {"changes", "decision"}):
        return {}, "expected a top-level 'changes' key and optionally 'decision'"
    changes = payload["changes"]
    if not isinstance(changes, list):
        return {}, "'changes' must be an array"
    decision = payload.get("decision", "apply" if changes else "no_change")
    if decision not in ("apply", "no_change", "clarify"):
        return {}, "decision must be apply, no_change or clarify"
    if (decision == "apply") != bool(changes):
        return {}, "apply requires changes; clarify and no_change require an empty array"
    normalized: dict[str, tuple[str, Any]] = {}
    for change in changes:
        if not isinstance(change, dict) or set(change) != {"field", "operation", "value"}:
            return {}, "each change needs exactly field, operation and value"
        field, operation, value = (change[key] for key in ("field", "operation", "value"))
        if not isinstance(field, str) or field not in {"budget", "preference", "usage"}:
            return {}, f"unsupported field: {field!r}"
        if field in normalized:
            return {}, f"multiple changes for {field}"
        if not isinstance(operation, str):
            return {}, f"invalid operation type for {field}"
        if field == "budget":
            if operation not in {"set", "increase_by", "decrease_by", "tentative"}:
                return {}, f"unsupported budget operation: {operation}"
            # bool is a subclass of int; require int exactly.
            if type(value) is not int or value <= 0:
                return {}, "budget value must be a positive integer in rupees"
        else:
            if operation not in ({"set", "remove"} if field == "preference" else {"set"}):
                return {}, f"unsupported {field} operation: {operation}"
            if not isinstance(value, str) or not value.strip():
                return {}, f"{field} value must be a nonempty string"
            # Whitespace and case do not change the intended named value.
            # No fuzzy matching, alias resolution or spelling correction.
            value = " ".join(value.split()).casefold()
        normalized[field] = (operation, value)
    return normalized, None


def describe_differences(expected: dict, actual: dict) -> list[dict]:
    errors = []
    for field in sorted(expected.keys() | actual.keys()):
        if field not in actual:
            errors.append({"type": "missing_change", "field": field,
                           "expected": list(expected[field])})
        elif field not in expected:
            errors.append({"type": "unexpected_change", "field": field,
                           "actual": list(actual[field])})
        elif expected[field] != actual[field]:
            errors.append({"type": "incorrect_change", "field": field,
                           "expected": list(expected[field]), "actual": list(actual[field])})
    return errors


def evaluate(labels: dict[str, dict], predictions: dict[str, dict]) -> dict:
    """Compare exact normalized operation sets; missing predictions count as fails."""
    if not labels:
        raise ValueError("evaluation requires at least one labeled case")
    extra = predictions.keys() - labels.keys()
    if extra:
        raise ValueError("unexpected prediction IDs: " + ", ".join(sorted(extra)))
    cases = []
    for case_id, label in labels.items():
        expected, label_error = validate_changes(label.get("expected"))
        category = label.get("category")
        if label_error or not isinstance(category, str) or not category.strip():
            raise ValueError(f"invalid ground truth {case_id}: {label_error or 'category missing'}")
        expected_decision = label["expected"].get("decision", "apply" if expected else "no_change")
        result = {"id": case_id, "category": category, "parse_ok": False,
                  "schema_ok": False, "semantic_ok": False, "errors": [],
                  "expected_decision": expected_decision, "actual_decision": None,
                  "false_mutation": False, "unsafe_false_mutation": False}
        prediction = predictions.get(case_id)
        if prediction is None:
            result["errors"] = [{"type": "missing_prediction"}]
        elif not isinstance(prediction.get("response"), str):
            result["errors"] = [{"type": "invalid_prediction_envelope",
                                 "detail": "'response' must be a string"}]
        elif len(prediction["response"]) > 65536:
            result["errors"] = [{"type": "oversize_response", "detail": "response exceeds 65536 characters"}]
        else:
            try:
                parsed = strict_json(prediction["response"])
            except ValueError as exc:
                result["errors"] = [{"type": "parse_error", "detail": str(exc)}]
            else:
                result["parse_ok"] = True
                actual, schema_error = validate_changes(parsed)
                if schema_error:
                    result["errors"] = [{"type": "schema_error", "detail": schema_error}]
                else:
                    result["schema_ok"] = True
                    decision = parsed.get("decision", "apply" if actual else "no_change")
                    result["actual_decision"] = decision
                    result["errors"] = describe_differences(expected, actual)
                    if "decision" in label["expected"] and decision != expected_decision:
                        result["errors"].append({"type": "incorrect_decision",
                                                 "expected": expected_decision, "actual": decision})
                    result["false_mutation"] = bool(actual) and expected_decision != "apply"
                    result["unsafe_false_mutation"] = result["false_mutation"] and any(
                        op != "tentative" for op, value in actual.values()
                    )
                    result["semantic_ok"] = not result["errors"]
        cases.append(result)
    summary = summarize(cases)
    by_category = {category: summarize([row for row in cases if row["category"] == category])
                   for category in sorted({r["category"] for r in cases})}
    return {"summary": summary, "by_category": by_category, "cases": cases}


def summarize(cases: list[dict]) -> dict:
    count = len(cases)
    error_counts = Counter(error["type"] for case in cases for error in case["errors"])
    parse_pass = sum(case["parse_ok"] for case in cases)
    schema_pass = sum(case["schema_ok"] for case in cases)
    semantic_pass = sum(case["semantic_ok"] for case in cases)
    return {"cases": count, "parse_pass": parse_pass, "schema_pass": schema_pass,
            "semantic_pass": semantic_pass,
            "parse_rate": parse_pass / count,
            "schema_rate": schema_pass / count,
            "semantic_accuracy": semantic_pass / count,
            "clarification_cases": sum(case["expected_decision"] == "clarify" for case in cases),
            "clarification_correct": sum(case["expected_decision"] == "clarify" and case["semantic_ok"] for case in cases),
            "false_mutation_cases": sum(case["false_mutation"] for case in cases),
            "unsafe_false_mutation_cases": sum(case["unsafe_false_mutation"] for case in cases),
            "errors": dict(sorted(error_counts.items()))}
