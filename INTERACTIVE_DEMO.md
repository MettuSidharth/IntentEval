# Interactive local demo

Run from this project folder:

    python -m intenteval.web_demo --port 8766

Open http://127.0.0.1:8766/ in a browser on the same computer. Stop the server with Ctrl+C. It is bound only to local loopback and does not call or expose any external service.

The page uses actual functions in intenteval/rules.py and intenteval/core.py. Try a labelled example and compare the plain-language proposals, guard outcomes and final state. Change any input to experiment: correctness badges disappear since a custom message has no predetermined answer. Raw JSON and error details are expandable evidence rather than the main interface.

The two engines are deterministic Python text-pattern extractors, not an LLM. Both run every time you compare. The state guard checks whether a proposed mutation is structurally valid and within its narrow constraints; it cannot prove the customer intended it. An allowed mutation may still be incorrect. The hard negation preset still demonstrates this limitation. The foreign-currency example was previously wrong; a subsequent safety recheck now returns clarification for that explicit pattern. See [SAFETY_RECHECK.md](docs/SAFETY_RECHECK.md). Custom input support remains the original narrow rule grammar.

The browser is a local UI for the educational mini-project, not a hosted or live shopping assistant. No requests are transmitted to AI providers. Inputs are not stored by the demo and no real transaction is performed.

Run all tests, including actual local HTTP endpoint requests:

    python -m unittest discover -s tests -v


[Workflow diagram](docs/workflow.svg) — visual explanation of the actual, fictional labelled budget-increase example. The interactive dashboard is separate.
