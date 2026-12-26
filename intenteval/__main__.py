"""Run as: python -m intenteval demo | evaluate | compare."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import evaluate, load_jsonl

ROOT = Path(__file__).resolve().parents[1]


def build_report(labels: Path, prediction_paths: list[Path]) -> dict:
    labeled = load_jsonl(labels)
    fixtures = {(ROOT / "data" / name).resolve()
                for name in ("baseline_a.jsonl", "baseline_b.jsonl")}
    results = []
    for path in prediction_paths:
        provenance = ("Hand-authored synthetic fixture; not a model run."
                      if path.resolve() in fixtures else "External saved predictions; evaluator did not run a model.")
        results.append({"name": path.name, "provenance": provenance,
                        **evaluate(labeled, load_jsonl(path))})
    return {"results": results}


def render_text(report: dict) -> None:
    for run in report["results"]:
        summary = run["summary"]
        n = summary["cases"]
        print(f"\n{run['name']}  ({n} labeled cases)")
        print(f"  {run['provenance']}")
        for title, metric, passed in [
            ("JSON parse", "parse_rate", "parse_pass"),
            ("Schema valid", "schema_rate", "schema_pass"),
            ("Semantic accuracy", "semantic_accuracy", "semantic_pass"),
        ]:
            print(f"  {title:<19} {summary[metric]:>6.1%}  ({summary[passed]}/{n})")
        print("  Category breakdown:")
        for category, stats in run["by_category"].items():
            print(f"    {category:<23} {stats['semantic_pass']}/{stats['cases']}")
        print("  Failed cases:")
        for case in run["cases"]:
            if not case["semantic_ok"]:
                errors = ", ".join(
                    err["type"] + (":" + err["field"] if "field" in err else "")
                    for err in case["errors"]
                )
                print(f"    {case['id']}: {errors}")
        if summary["semantic_pass"] == n:
            print("    None")
    if len(report["results"]) == 2:
        left, right = report["results"]
        delta = (right["summary"]["semantic_accuracy"] -
                 left["summary"]["semantic_accuracy"]) * 100
        print(f"\nSemantic accuracy change (second minus first): {delta:+.1f} percentage points")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline structured intent evaluator")
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser("demo", help="compare two bundled fictional baselines")
    demo.add_argument("--report", type=Path, help="save machine-readable JSON report")
    for command, description in [("evaluate", "evaluate one prediction file"),
                                 ("compare", "compare two prediction files")]:
        p = sub.add_parser(command, help=description)
        p.add_argument("--labels", type=Path, required=True)
        p.add_argument("--predictions", type=Path, required=True,
                       nargs=1 if command == "evaluate" else 2)
        p.add_argument("--report", type=Path, help="save machine-readable JSON report")
    stress = sub.add_parser("stress", help="run actual local rule extractors on challenge data")
    stress.add_argument("--per-family", type=int, default=40, help="generated variants per each of 30 families")
    stress.add_argument("--seed", type=int, default=20261224)
    stress.add_argument("--report", type=Path, help="save detailed JSON report")
    stress.add_argument("--labels-out", type=Path, help="export generated synthetic labels")
    args = parser.parse_args(argv)
    try:
        if args.command == "stress":
            from .challenge import report_benchmark, seeded_labels, write_labels
            protected = {p.resolve() for p in (ROOT / "data").glob("*.jsonl")}
            generated_paths = [p for p in (args.report,args.labels_out) if p is not None]
            if any(p.resolve() in protected for p in generated_paths):
                raise ValueError("stress output cannot overwrite a bundled dataset")
            if len(generated_paths) == 2 and generated_paths[0].resolve() == generated_paths[1].resolve():
                raise ValueError("report path and label path must be distinct")
            report = report_benchmark(args.per_family, args.seed)
            print("LOCAL RULE-BASED TESTS (not LLM performance).")
            for key in ("synthetic", "heldout", "public_negative_control"):
                print(f"\n{key.upper()}:")
                for run in report[key]:
                    stats = run["summary"]
                    print(f"  {run['name']}: {stats['semantic_pass']}/{stats['cases']} semantic "
                          f"({stats['semantic_accuracy']:.1%}), false mutation={stats['false_mutation_cases']}, "
                          f"clarifications={stats['clarification_correct']}/{stats['clarification_cases']}, "
                          f"exceptions={sum(run['predictor_exceptions'].values())}, "
                          f"p95 local={run['latency_us']['p95']:.1f} us")
            faults = report["fault_injection"]
            print(f"\nFault detections: {faults['correct_detections']}/{faults['expected_detections']}")
            if args.labels_out:
                digest = write_labels(args.labels_out, seeded_labels(args.per_family, args.seed))
                print(f"Synthetic labels: {args.labels_out} (SHA256 {digest})")
            if args.report:
                args.report.parent.mkdir(parents=True, exist_ok=True)
                args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
                print(f"JSON report: {args.report}")
            return 0
        if args.command == "demo":
            print("SYNTHETIC DEMO: hand-authored fictional predictions, not measured LLM runs.")
            labels = ROOT / "data/labels.jsonl"
            predictions = [ROOT / "data/baseline_a.jsonl", ROOT / "data/baseline_b.jsonl"]
        else:
            labels = args.labels
            predictions = args.predictions
        if args.report and args.report.resolve() in {p.resolve() for p in [labels, *predictions]}:
            raise ValueError("report path must not overwrite a label or prediction file")
        report = build_report(labels, predictions)
        if args.command == "demo":
            report["source"] = "Hand-authored synthetic demonstration; not live model results."
        render_text(report)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"\nJSON report: {args.report}")
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
