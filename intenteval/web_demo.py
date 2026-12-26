"""Interactive local demonstration of the existing IntentEval rules and guard."""
from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .core import evaluate, load_jsonl, strict_json
from .rules import MAX_BUDGET, guarded, simple, state_guard

PACKAGE = Path(__file__).resolve().parent
DATA = PACKAGE.parent / "data"
MAX_REQUEST = 16384
PRESET_IDS = [
    ("relative_up-0000", "Raise budget", "The number is a delta, not a replacement."),
    ("cancel_budget-0000", "Cancel update", "A later cancellation overrides the earlier request."),
    ("tentative-0000", "Maybe budget", "Tentative amounts must stay separate from confirmed budgets."),
    ("ambiguity_range-0000", "Two possible amounts", "Ask for clarification rather than picking one."),
    ("price_not_budget-0000", "Price question", "Asking a price is not authorization to alter a stored budget."),
    ("preference_withdraw-0000", "Remove a preference", "Withdrawal should remove the existing preference, not set it."),
    ("no_base-0000", "Missing starting budget", "A relative increase requires a confirmed starting budget."),
    ("holdout-02", "Hard case: negation", "A deliberately hard labelled case where the guarded extractor can still be wrong."),
    ("holdout-22", "Hard case: currency", "A foreign-currency amount cannot safely be treated like rupees."),
]


def presets() -> dict[str, dict]:
    labels = load_jsonl(DATA / "stress_labels.jsonl")
    labels.update(load_jsonl(DATA / "holdout_challenge.jsonl"))
    return {
        key: {**labels[key], "title": title, "lesson": lesson}
        for key, title, lesson in PRESET_IDS
    }


def clean_input(data: Any) -> tuple[str, dict, str | None]:
    if not isinstance(data, dict) or set(data) - {"utterance", "before", "preset_id"}:
        raise ValueError("Provide utterance, before, and an optional preset_id.")
    text = data.get("utterance")
    before = data.get("before")
    if not isinstance(text, str) or not text.strip() or len(text) > 2000:
        raise ValueError("Enter a customer message (1 to 2000 characters).")
    if not isinstance(before, dict) or set(before) - {"budget", "preference", "usage"}:
        raise ValueError("Invalid starting state.")
    state: dict[str, Any] = {}
    budget = before.get("budget")
    if budget is not None:
        if type(budget) is not int or not 1 <= budget <= MAX_BUDGET:
            raise ValueError("Starting budget must be blank or an integer between 1 and 1,000,000 rupees.")
        state["budget"] = budget
    for name in ("preference", "usage"):
        if name in before:
            value = before[name]
            if not isinstance(value, str) or len(value) > 150:
                raise ValueError(f"{name} must be text of at most 150 characters.")
            if value.strip():
                state[name] = value.strip()
    preset_id = data.get("preset_id")
    if preset_id is not None and not isinstance(preset_id, str):
        raise ValueError("Invalid preset ID.")
    return text.strip(), state, preset_id


def describe_proposal(proposal: dict) -> str:
    decision = proposal.get("decision")
    if decision == "clarify":
        return "Ask for clarification before changing any customer data."
    if not proposal.get("changes"):
        return "Make no update to the customer data."
    messages = []
    for change in proposal["changes"]:
        field, op, value = (change[k] for k in ("field", "operation", "value"))
        if field == "budget":
            number = f"INR {value:,}"
            messages.append({
                "set": f"Replace the confirmed budget with {number}.",
                "increase_by": f"Increase the confirmed budget by {number}.",
                "decrease_by": f"Decrease the confirmed budget by {number}.",
                "tentative": f"Record {number} as tentative; do not replace the confirmed budget.",
            }[op])
        elif op == "remove":
            messages.append(f"Remove the {field}: {value}.")
        else:
            messages.append(f"Store the {field}: {value}.")
    return " ".join(messages)


def compare(data: Any, all_presets: dict | None = None) -> dict:
    utterance, before, preset_id = clean_input(data)
    if all_presets is None:
        all_presets = presets()
    labelled = all_presets.get(preset_id)
    # Gold labels apply only to an exact preset. Changing any input loses the score.
    if labelled is not None and (
        utterance != labelled["utterance"].strip() or before != labelled["before"]
    ):
        labelled = None

    def result(name, predictor):
        proposal = predictor(utterance, dict(before))
        after, error = state_guard(before, proposal)
        correctness = None
        if labelled is not None:
            key = labelled["id"]
            scored = evaluate({key: labelled}, {key: {"response": json.dumps(proposal)}})
            item = scored["cases"][0]
            correctness = {"matched": item["semantic_ok"], "errors": item["errors"]}
        if error:
            guard_text = "Blocked. The starting state is preserved: " + error + "."
        elif proposal["decision"] == "clarify":
            guard_text = "Hold the state and ask the customer to clarify."
        elif not proposal["changes"]:
            guard_text = "Nothing to commit; the state stays the same."
        else:
            guard_text = "Allowed by the state guard. This does not guarantee the intent is correct."
        return {
            "name": name, "proposal": proposal, "description": describe_proposal(proposal),
            "state_after": after, "guard_error": error, "guard_text": guard_text,
            "correctness": correctness,
        }

    expected = None
    if labelled is not None:
        expected = {
            "id": labelled["id"], "title": labelled["title"], "lesson": labelled["lesson"],
            "proposal": labelled["expected"],
            "description": describe_proposal(labelled["expected"]),
            "state_after": state_guard(before, labelled["expected"])[0],
        }
    return {
        "utterance": utterance, "before": before, "expected": expected,
        "results": [
            result("Naive keyword extractor", simple),
            result("State-aware guarded extractor", guarded),
        ],
    }


class DemoServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int = 8766):
        super().__init__(("127.0.0.1", port), Handler)
        self.presets = presets()


class Handler(BaseHTTPRequestHandler):
    server_version = "IntentEvalDemo/1.0"

    def log_message(self, *args):
        # Avoid persisting customer input; this local demonstration has no log store.
        pass

    def _reply(self, code: int, content_type: str, payload: bytes):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, code: int, payload: dict):
        self._reply(code, "application/json; charset=utf-8", json.dumps(
            payload, ensure_ascii=False).encode("utf-8"))

    def _drain_rejected_body(self):
        """Drain only small rejected POST bodies for an orderly Windows TCP close.

        Reject before parsing; large/unknown bodies are never consumed. A short
        timeout prevents a client from delaying an error indefinitely.
        """
        if self.command != "POST":
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return
        if not 0 < length <= MAX_REQUEST * 4:
            return
        former = self.connection.gettimeout()
        try:
            self.connection.settimeout(0.25)
            self.rfile.read(length)
        except (OSError, ValueError):
            pass
        finally:
            self.connection.settimeout(former)

    def _local_host(self) -> bool:
        port = self.server.server_port
        expected = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get("Host") not in expected:
            self._drain_rejected_body()
            self._json(403, {"error": "Only local loopback requests are accepted."})
            return False
        origin = self.headers.get("Origin")
        if origin and origin not in {f"http://{host}" for host in expected}:
            self._drain_rejected_body()
            self._json(403, {"error": "Cross-origin requests are not accepted."})
            return False
        return True

    def do_GET(self):
        if not self._local_host():
            return
        if self.path == "/":
            self._reply(200, "text/html; charset=utf-8",
                        (PACKAGE / "web_demo.html").read_bytes())
        elif self.path == "/api/presets":
            self._json(200, {"presets": [
                {k: row[k] for k in ("id", "title", "lesson", "utterance", "before")}
                for row in self.server.presets.values()
            ]})
        else:
            self._json(404, {"error": "Not found."})

    def do_POST(self):
        if not self._local_host():
            return
        if self.path != "/api/compare":
            self._drain_rejected_body()
            self._json(404, {"error": "Not found."})
            return
        if self.headers.get_content_type() != "application/json":
            self._drain_rejected_body()
            self._json(415, {"error": "JSON request required."})
            return
        try:
            length = int(self.headers.get("Content-Length", "-1"))
            if not 0 < length <= MAX_REQUEST:
                self._drain_rejected_body()
                raise ValueError("Invalid request length.")
            body = self.rfile.read(length).decode("utf-8")
            data = strict_json(body)
            result = compare(data, self.server.presets)
        except (ValueError, UnicodeError) as exc:
            self._json(400, {"error": str(exc)})
            return
        self._json(200, result)


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(description="Run IntentEval interactive local demo.")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    try:
        server = DemoServer(args.port)
    except OSError as exc:
        parser.exit(2, f"Cannot start demo: {exc}\n")
    print(f"IntentEval local demo: http://127.0.0.1:{server.server_port}/", flush=True)
    print("No external service is called. Press Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
