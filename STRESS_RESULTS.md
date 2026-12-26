# IntentEval: adversarial testing report

**Historical report for the original released rules.** A December 26 safety recheck changed the guarded rules. The outcomes below remain original measured evidence; the old holdout is now a reused regression set, not an independent evaluation of the updated rules. See [SAFETY_RECHECK.md](docs/SAFETY_RECHECK.md) for current results: 21/21 targeted cases, 21/30 reused old holdout, and one unsafe false mutation still observed in that holdout.

## What changed

The original project evaluates saved structured responses through syntax, schema and semantic gates. The stress version runs two actual local deterministic extractors: a simple keyword/absolute-budget baseline and a context-aware rule extractor with an explicit clarify/no-change/apply decision plus atomic state validation. Rules receive only the utterance and existing state, never labels, case identifiers, source tags or categories. The guarded extractor can refuse missing base budgets, conflicting amounts, impossible limits and incorrect removal targets. Tentative amounts are stored separately, not silently committed as confirmed. JSON parsing now rejects duplicate keys, non-finite numbers, nesting beyond 100 levels, and raw responses over 65,536 characters.

The tool still is not a live AI agent, does not make purchases, and does not send any external requests.

## Reproduce

From this repo, Python 3.10+ (no dependencies):

    python -m intenteval stress --report reports/stress_report.json --labels-out reports/stress_labels.jsonl
    python -m intenteval stress --per-family 400 --seed 20261225
    python -m unittest discover -s tests -v
    python -m intenteval demo

Detailed output includes failures by category, exact field/operation changes, clarification and false-mutation counts, exception counts, and median/p95/max local timing (microseconds for predictor plus response serialization, not network or end-to-end agent latency).

## Measured results

Executed on Python 3.12 Linux. Both extractors produced valid JSON and valid schemas for all of these benchmark inputs. Scores below are exact matches of the labelled operations and decisions.

| Dataset / metric | Naïve rules | State-aware guarded rules |
|---|---:|---:|
| Seeded synthetic regression, 30 families × 40 | 160/1,200 (13.3%) | 1,120/1,200 (93.3%) |
| Protected cases with false mutation in that suite | 480 | 0 |
| Correct clarifications, default suite | 0/360 | 360/360 |
| Larger run, 30 families × 400, another seed | 1,600/12,000 (13.3%) | 11,200/12,000 (93.3%) |
| False mutations, larger run | 4,800 | 0 |
| **Separate held-out 30 scenarios** | **7/30 (23.3%)** | **19/30 (63.3%)** |
| Held-out false mutations | 9 | 3 |
| Held-out correct clarifications | 0/10 | 8/10 |
| ABCD public negative-control subset, separately scored | 15/16 | 16/16 |
| Prediction exceptions in all suites | 0 | 0 |

15/15 intentionally corrupted prediction cases were identified correctly (missing/malformed/truncated, duplicate keys/fields, code fence, bad envelope, oversized/deep nesting, wrong type/operation, conflicting decision and changes, valid but wrong change). All 34 unit/CLI/regression tests passed in this original benchmark. The release additionally contains 11 local HTTP and interactive-demo tests, for a total of 45.

Example single execution: default suite p95 local predictor + serialization latency 42.7 µs naive and 83.5 µs guarded; scale run 19.0/60.2 µs. Timings depend on hardware, interpreter warmup and scheduling; not a performance SLA or measured LLM latency.

## Failures, fixes and what remains weak

During the initial 1,200-case run, guarded rules scored 1,040/1,200 (86.7%), with 40 unsafe false mutations. Two defects were traced and fixed:
- A relative request "add an amount to my budget" was mistaken for an absolute replacement because a broad "to" check ignored syntax. Require an amount after "to" to distinguish a target from a delta; the guard can now reject relative updates without a known base.
- Fractional rupee values were being silently treated as no-change. A numeric token that could not be parsed as a supported integer now triggers clarification for budget requests.

The fixed regression suite scores higher, but because those same examples informed repairs, this is not held-out accuracy. The seeded set still fails two unseen-paraphrase families (80 total variants: implicit spending-ceiling phrasing and "strike off shortlist" withdrawals).

The held-out set was introduced after rules were frozen and was not used to tune them. It exposes 11 failures, including negation where the later amount is rejected, implicit removal, indirect usage, a third-party price, unsupported actions, pronoun references, Telugu tentative/withdrawal forms, foreign currency, prompt-like text and compound uncertain requests. The 3 remaining false mutations on that set are important: "guarded" means bounded state changes and explicit abstention for known patterns, **not a production security guarantee**. A valid-looking but wrong budget can still pass range validation. Exact interpretation, currency handling and robust multilinguality need better models/independent labels.

The public data score is only a narrow out-of-domain/no-mutation control adapted from 16 non-identifying ABCD sample turns. It does not measure original ABCD intent accuracy, and was not pooled into either synthetic score. See DATA_SOURCES.md for source attribution, MIT license and public datasets reviewed.

## Honest takeaway

This is a runnable local engineering experiment showing a useful evaluation workflow, structured fault injection, failure diagnosis, state-invariant validation, and transparent separation of regression, holdout and external negative-control slices. The high 93.3% score on correlated generated cases is **not** a real-world model result; the original 63.3% holdout was more informative about weaknesses at that time, though still author-designed. No paid API, customer record or production pilot was used. Do not claim general LLM accuracy or that the prototype is safe for actual transactions.
