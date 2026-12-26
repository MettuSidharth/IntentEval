# IntentEval — targeted safety recheck (2026-12-26)

This is AI-assisted engineering work over the actual rule-based extractor and local state guard, not a trained LLM or deployed agent. All new inputs are fictional and exercise specific known failure classes. No customer records, account data, hosted AI calls, or transactions were used.

## What broke, and what changed

A repeat audit used custom requests against `intenteval.web_demo.compare` rather than only the public demo's fixed label bank. The prior released commit (`df77a7be350b4cb3d1a1bc7eae1daa280f0f3231`) produced syntactically valid but inappropriate changes:

| Custom example (starting budget INR 24,500) | Prior behavior | Revised behavior |
|---|---|---|
| Do not raise my budget by 5000. | Increases to 29,500 | Preserve state |
| Set my budget to USD 900. | Replaces with INR 900 | Clarify; no currency conversion |
| Set my budget to 1,0,00,0 rupees. | Replaces with 10,000 | Clarify malformed grouping |
| Set my budget to 30k, not 25k. | Replaces with 25,000 | Clarify; do not commit rejected amount |
| I do not prefer portable projector. | Stores the denied preference | Clarify withdrawal scope |

The revised *guarded* extractor (baseline remains unchanged) recognizes bounded English direct-update negation, explicit foreign-currency tokens, malformed Western/Indian comma grouping and a number explicitly rejected after another number. Negated preference requests clarify rather than guessing a remove operation. These checks happen before proposing a mutation, complementing the existing transactional structural/range guard. They do not perform general language understanding, exchange-rate conversion, or reliable multilingual intent extraction.

## Results

| Audit slice | Original | Safety revision |
|---|---:|---:|
| 21 targeted custom scenarios, exact decision + complete resulting state | 5/21 | 21/21 |
| 16 protected custom scenarios with unintended state mutation | 15/16 | 0/16 |
| 5 positive custom controls | 5/5 | 5/5 |
| Seeded 1,200-case regression, exact operations and decision | 1,120/1,200 | 1,120/1,200 |
| **Previously frozen 30-case set, now reused after fixes** | 19/30 | 21/30 |
| False mutations on that reused 30-case set | 3 | 1 |
| Correct clarifications on that reused 30-case set | 8/10 | 9/10 |
| ABCD negative-control subset | 16/16 | 16/16 |

The 21 cases were deliberately chosen to expose and check the edits; **they are a regression suite, not a novel independent evaluation**. Previously frozen examples were inspected during the recheck, so the 21/30 must not be called fresh holdout performance. All original 45 automated tests plus four new test methods (21 subcases) pass, 49 total. The original hard-currency demo assertion was updated to validate a still-failing negation preset, while the exact original currency example is covered in the new safety regression.

Python and the prepared matching browser port were compared on the 1,258 bundled label rows (12 illustrative, 1,200 synthetic, 30 reused, 16 ABCD negatives), all 76 public selectable examples, and 21 custom regression prompts. Proposals, final states, guard errors and label correctness were exactly equal on the bundled and public labels; proposals and states were equal on the new targeted cases. The static source UI handlers were additionally exercised on each public selector case, the reset action and invalid programmatic edits, using a minimal DOM stub. That is a source-level control test, not a physical browser screenshot or arbitrary custom-input support. The public demo uses a finite, readonly labelled case bank. The downloaded local tool accepts arbitrary fictional custom input, without claiming a correctness score for unlabelled queries.

## Reproduce

From the current repo (Python 3.10+, no dependencies):

```bash
python -B -m unittest discover -s tests -v
python -B -m intenteval.safety_audit > safety-audit-current.json
python -m intenteval.web_demo --port 8766
```

The exact targeted inputs and expected outcomes live in `data/safety_recheck_cases.json`; observed prior and revised per-case outputs are in [safety_recheck_results.json](safety_recheck_results.json). For historical behavior, use the original released commit in a separate checkout and run its functions against the same case file. The original [stress report](../STRESS_RESULTS.md) remains historical, unmodified in its recorded figures.

## What still breaks

Nine cases in the reused 30-case set remain incorrect. The known `holdout-10` third-party-reference case still causes a false budget mutation; the unfamiliar negation wording can lead to unnecessary clarification, and Telugu/mixed-language and compound intents still miss. An allowed change may be wrong despite a valid schema, and unrecognized currency/negation patterns can still escape narrow rules. Never treat the toolkit as a production security mechanism or safe real-user transaction engine. Independently labelled, diverse multilingual dialogues and representative real model responses are needed before making claims about real assistants.
