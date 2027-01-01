# IntentEval

**Valid JSON is not the same as correct intent.** An offline evaluation toolkit for structured shopping-assistant responses, with deterministic baseline extractors and a local interactive dashboard.

![IntentEval workflow: two actual rule outputs for a fictional labelled budget-increase case](docs/workflow.svg)

## Abstract

A shopping assistant might interpret a request to *increase* a budget as authorization to replace it, or confuse a tentative price with a confirmed preference. Both outputs can be well-formed JSON and still be wrong. IntentEval checks strict JSON parsing, schema conformance and semantic agreement independently, reports field-level errors, and demonstrates why state validation cannot replace intent evaluation. It includes a deterministic stress benchmark, a transactional state guard and an interactive browser demo. It is an educational Python project, not a deployed shopping agent or a measured language-model benchmark.

## Try it locally

Python 3.10 or newer; **no third-party packages, API keys, provider calls, or external network requests.** Run from the repository directory.

    # Interactive dashboard
    python -m intenteval.web_demo --port 8766

    # Evaluate 12 illustrative fixtures
    python -m intenteval demo

    # Reproduce stress benchmark
    python -m intenteval stress --report reports/stress_report.json

    # Scale to 12,000 correlated variants
    python -m intenteval stress --per-family 400 --seed 20261225

    # Automated tests
    python -B -m unittest discover -s tests -v

Open **http://127.0.0.1:8766/** after starting the dashboard; stop it with Ctrl+C. Choose a labelled challenge or type a fictional message. See the naive and context-aware proposals, guard decision, before/after state and expandable JSON. Custom input has no gold label and therefore no accuracy score. The server is loopback-only and does not persist input or perform transactions. On Windows use py instead of python if needed.

[Interactive demo instructions](INTERACTIVE_DEMO.md)

## What actually happens

1. Load existing state and the utterance (budget, preference or usage).
2. Extract proposed operations with two local deterministic rule engines.
3. Check structural validity and apply the entire allowed change atomically to a copy of state.
4. Compare predicted operations and decisions with the gold label when available.

In the workflow image above, the fictional customer's original budget is INR 24,500 and they ask to increase it by INR 3,500. Both proposals pass the state guard; naive SET leaves INR 3,500, while INCREASE_BY yields the expected INR 28,000. Only the latter matches the label. This is a real execution of bundled preset relative_up-0000, not a fabricated LLM response.

## December 26 safety recheck

New custom-input testing exposed direct negation, foreign-currency amounts, malformed digit grouping and trailing rejected amounts being incorrectly committed. A conservative update now preserves state or requests clarification on those recognized patterns. This does not make the narrow grammar a safe transaction engine.

The targeted, deliberately authored 21-case regression check went from **5/21 to 21/21 correct decision and final state**. Among 16 negated/invalid requests, the old version mutated state 15 times; the revised one mutated none. All five positive controls still worked. The original 1,200 seeded regression cases remained 1,120/1,200. The previously frozen 30-case set, now reused after edits and therefore **not a new holdout**, improved from 19/30 to 21/30 exact matches; one unsafe false mutation remains. See [SAFETY_RECHECK.md](docs/SAFETY_RECHECK.md) for methodology, case-level evidence, exact reproduction and limitations.

## Historical evaluation results (original released rules)

The benchmark executes real local rules, not a language model. The regression generator has only **30 scenario families**, so 1,200 or 12,000 variants are correlated, not independent conversations. Its cases informed two fixes; the separate 30-item hand-authored holdout was added after the rules were frozen and was not used for tuning.

| Test slice | Naive | Guarded |
|---|---:|---:|
| Synthetic regression (1,200) | 160 / 1,200 (13.3%) | 1,120 / 1,200 (93.3%) |
| False mutations, regression | 480 | 0 |
| Holdout exact match (30) | 7 / 30 (23.3%) | 19 / 30 (63.3%) |
| Holdout false mutations | 9 | 3 |
| Holdout correct clarifications | 0 / 10 | 8 / 10 |
| ABCD negative-control sample (16) | 15 / 16 | 16 / 16 |

The larger run reproduced the same proportions; 15/15 injected malformed response faults were detected. The original guarded extractor failed **11 of 30** holdout cases, including negation, foreign currencies, and some multilingual or compound requests. Three false mutations remained in that original run. The guard is not a production safety guarantee. The 16 delexed public ABCD turns have adapted no-change labels; this is not the official ABCD intent benchmark.

The original 12 illustrative prediction fixtures are separately hand-authored. Fictional A has 6/12 semantic matches; fictional B has 9/12 despite 12/12 parse and schema passes. These fixtures illustrate a metric distinction, not improvement by a real model.

Original release verification: 45 automated tests on Windows (Python 3.11), including actual loopback HTTP endpoints. After this safety recheck, 49 passed in the cloud (Python 3.12). The original stress methodology and measured results are documented in [STRESS_RESULTS.md](STRESS_RESULTS.md). Data licensing, source provenance and hashes are documented in [DATA_SOURCES.md](DATA_SOURCES.md).

## Evaluate your own offline outputs

    python -m intenteval evaluate --labels data/labels.jsonl --predictions data/baseline_a.jsonl
    python -m intenteval compare --labels data/labels.jsonl --predictions data/baseline_a.jsonl data/baseline_b.jsonl --report reports/comparison.json

Input is UTF-8 JSONL. Predictions preserve the raw response as a string so malformed JSON can still be evaluated.

**Label**

    {"id":"case-01","category":"budget","before":{"budget":24500},"utterance":"Raise my budget by 3500.","expected":{"decision":"apply","changes":[{"field":"budget","operation":"increase_by","value":3500}]}}

**Prediction**

    {"id":"case-01","response":"{\"decision\":\"apply\",\"changes\":[{\"field\":\"budget\",\"operation\":\"increase_by\",\"value\":3500}]}"}

Budget operations: set, increase_by, decrease_by, tentative; preference: set or remove; usage: set. Decisions: apply, no_change or clarify. Duplicate fields and IDs are rejected. Missing predictions count as failures. Syntax, schema and semantic exact-match metrics use all labelled cases as their denominator.

## Project map

| Path | Purpose |
|---|---|
| intenteval/core.py | Strict parser, schema, operation matching and error categories |
| intenteval/rules.py | Two rule extractors and state guard |
| intenteval/challenge.py | Seeded stress generator and fault injection |
| intenteval/__main__.py | CLI and reports |
| intenteval/web_demo.py, web_demo.html | Local interactive HTTP dashboard |
| data/ | Teaching fixtures, seeded regression, frozen holdout and delexed public negative control |
| tests/ | CLI, regression, malformed input and HTTP tests |
| docs/workflow.svg | Original visual explanation of the real labelled example |

### Budget ownership regression

The guarded demo now asks for clarification when an explicit other-person possessive modifies the budget (for example, `my friend's budget` or `her budget`), including mixed ownership. It preserves the whole starting state rather than applying the other person's amount. An explicit own-budget update for a gift recipient remains supported. The AI-assisted change adds 10 safety cases and 6 positive controls: `python -m unittest discover -s tests -p test_budget_ownership.py -v`. All 1,258 bundled labelled-row proposals and resulting states were unchanged against the previous revision. These are targeted regression checks, not independent accuracy estimates; arbitrary names, languages and more complex ownership statements remain unsupported.

## Limitations and provenance

This is a compact, **AI-assisted educational prototype**. The starter implementation, fixtures, tests, documentation and visual were developed with AI assistance. It has not been deployed or benchmarked on live LLM calls or real customer data. All synthetic data is fictional. The narrow public ABCD excerpt retains its attribution and MIT notice in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md); no private business or customer records are bundled. The third-party notice applies to those excerpts, not a blanket project license.

A next step would be an independently human-labelled, multilingual, multi-turn test set plus an adapter for preserved real model responses; only then can real model performance, latency and cost be measured. Review the implementation and reproduce the evaluation before representing it as your own engineering work.
