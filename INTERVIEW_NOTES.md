# Interview notes — IntentEval

## 30-second explanation (after reviewing/running it yourself)

IntentEval is a small evaluation harness for structured shopping-intent responses. A raw response can parse successfully yet fail because it missed a budget change or removed the wrong preference. The tool compares predictions with labeled operations using three gates: strict parsing, schema validation, and normalized exact match. It reports aggregate and per-case failures so it is easier to diagnose errors instead of relying only on JSON validity. The sample outputs are synthetic, not real model results. I am studying and reproducing the AI-assisted implementation.

## Explain the implementation

1. Why JSONL? Easy to append one raw output per case, inspect with any text editor, and join by stable IDs without relying on row order.
2. Why store the prediction as a string? A malformed response must still be recorded in a valid outer envelope; otherwise the evaluator cannot score it.
3. Why reject duplicate IDs? They create ambiguity about which prediction should be compared and might silently overwrite labels.
4. Why three independent metrics? Syntax validity, schema conformance and correct interpretation answer different questions. Exact match requires all three.
5. Why count missing responses in the denominator? Omitting failures can inflate accuracy and hide model/provider errors.
6. Why no fuzzy matching? This strict small benchmark is reproducible. Accepting all paraphrases or alternate operations would require a better-defined judge or state equivalence.
7. Why compare by field instead of array order? One operation per field is allowed; changing order should not affect semantics.

## Practice before claiming familiarity

- Run `python -m intenteval demo` and explain why baseline B scores 100% on parsing but only 75% semantic exact match.
- Open case 02 in the data, then explain why `"changes":[]` is not a correct answer.
- Duplicate one baseline file and fix its relative budget operation; run compare with the modified file. Explain how the metric changes, and why the demo is not a real model benchmark.
- Add a new label about a product-price question and intentionally make its prediction change a budget. Confirm it is classified as an unexpected change.
- Trace one prediction through `evaluate()`, `validate_changes()`, and `describe_differences()`. Explain complexity: indexing is linear in records, and per-case work is linear in the JSON and operation-set size (the allowed field set is tiny).
- Ask what a realistic follow-up needs: independent held-out test data, gold labels with review, real provider results, error attribution, and latency/cost logging.

Be precise about your own contribution. The initial implementation is AI-assisted; discuss what you personally reviewed, changed, tested or extended. Do not describe the fictional score as a measured LLM improvement.

## Stress follow-up

Run the stress CLI and explain the difference between the 1,200 regression cases (30 correlated families) and the separate 30-item held-out set. The guarded rule extractor corrected two diagnosed issues on the regression suite; the frozen rules still scored only 19/30 on the new holdout and sometimes mutated protected state. Explain why explicit clarification is different from saying no-change, why a guard must reject invalid relative changes atomically, and why a well-formed update may still be wrong. The ABCD sample is only a negative-control slice with adapted labels. See STRESS_RESULTS.md and DATA_SOURCES.md. These are deterministic local tests rather than AI provider results.
