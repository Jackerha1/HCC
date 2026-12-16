"""Send a file of questions to the legal test app through the service API and keep each answer with its trace.

usage (from HCC/HCC):
    python3 -I scripts/legal_eval_client.py --questions eval/gold-legal/dev-questions.jsonl --out run.json
                                            [--repeat 3] [--check-stable] [--user legal-eval] [--state chatflow-legal/state.json]

Each question row gives `question`, and may give `ask_date` (YYYY-MM-DD), `revision` (default candidate: the waiting
revision of the test knowledge base) and `history` (earlier questions of the conversation, oldest first: sent first, in
the same conversation). Every message is sent with the inputs ask_date and kb_revision, in blocking mode, and its trace
is read from GET /v1/legal/traces/<message_id>. A network failure is sent again (up to three tries); an answer is never
sent again, whatever it says.

Only the behaviour is read here, from the trace of a row that gives `expected`: the outcome against the expected
behaviour, and every node of `required_nodes` cited or quoted. The content is the grader's (it reads the output file).

The app and its key come from state.json and the key file it names; a state naming one of the running apps is refused,
and the key is never printed or written. The user `legal-smoke` is kept for the test questions on the running apps.
"""

import argparse
import http.client
import json
import pathlib
import socket
import sys
import time
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
STATE = HERE.parent / "chatflow-legal" / "state.json"
PROTECTED_APPS = {"860ac60f-c62d-4302-9a49-bd35b12b3371", "8acfa7d5-7e4d-41fd-bdcd-ead596204f7e"}
NETWORK_ERRORS = (urllib.error.URLError, http.client.HTTPException, ConnectionError, socket.timeout, TimeoutError)
RETRY_STATUSES = {502, 503, 504}
# the outcomes of each expected behaviour; a quote-only answer gives the provisions without the claims (counted apart)
EXPECTED_OUTCOMES = {
    "answer": {"answered", "quote_only"},
    "answer_conditional": {"answered_with_conditions"},
    "ask_subject": {"asked_back"},
    "not_in_force": {"not_in_force"},
    "refuse": {"refused"},
}


class Client:
    def __init__(self, base: str, key: str, *, user: str = "legal-eval", retry_wait: float = 2.0, timeout: float = 300):
        if user == "legal-smoke":
            raise SystemExit("refused: the user legal-smoke is kept for the test questions on the running apps")
        self.base, self._key, self.user, self.retry_wait, self.timeout = base.rstrip("/"), key, user, retry_wait, timeout

    def _call(self, method: str, path: str, body=None) -> tuple[int, dict]:
        data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
        for attempt in range(3):
            req = urllib.request.Request(self.base + path, data=data, method=method,
                                         headers={"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return resp.status, json.loads(resp.read() or b"{}")
            except urllib.error.HTTPError as exc:
                if exc.code not in RETRY_STATUSES or attempt == 2:
                    raw = exc.read()
                    try:
                        return exc.code, json.loads(raw or b"{}")
                    except ValueError:
                        return exc.code, {"error": raw.decode(errors="replace")[:300]}
            except NETWORK_ERRORS:
                if attempt == 2:
                    raise
            time.sleep(self.retry_wait)
        raise AssertionError("unreachable")

    def turn(self, query: str, inputs: dict, conversation_id: str) -> dict:
        started = time.monotonic()
        status, body = self._call("POST", "/v1/chat-messages", {
            "inputs": inputs, "query": query, "response_mode": "blocking", "conversation_id": conversation_id, "user": self.user,
        })
        seconds = round(time.monotonic() - started, 2)
        out = {"query": query, "status": status, "seconds": seconds, "answer": body.get("answer", ""),
               "message_id": body.get("message_id", ""), "conversation_id": body.get("conversation_id", conversation_id)}
        if status != 200:
            out["error"] = {k: body.get(k) for k in ("code", "message", "error") if body.get(k)}
            return out
        trace_status, trace = self._call("GET", f"/v1/legal/traces/{out['message_id']}")
        out["trace"] = trace if trace_status == 200 else None
        if trace_status != 200:
            out["trace_error"] = trace_status
        return out

    def ask(self, row: dict) -> dict:
        inputs = {"ask_date": row.get("ask_date") or "", "kb_revision": row.get("revision") or "candidate"}
        turns, conversation = [], ""
        for query in [*(row.get("history") or []), row["question"]]:
            turn = self.turn(query, inputs, conversation)
            turns.append(turn)
            conversation = turn.get("conversation_id") or conversation
            if turn["status"] != 200:
                break
        last = turns[-1]
        return {"id": row.get("id", ""), "question": row["question"], "answer": last.get("answer", ""), "trace": last.get("trace"),
                "turns": turns}

    def run(self, rows: list[dict]) -> list[dict]:
        return [self.ask(row) for row in rows]


def behaviour_problems(row: dict, result: dict) -> list[str]:
    """What the trace of a question's last turn shows against its expected behaviour (nothing for a row without one)."""
    expected = row.get("expected")
    if not expected:
        return []
    trace = result.get("trace")
    if not trace:
        return ["no trace"]
    outcome = trace.get("outcome")
    problems = [] if outcome in EXPECTED_OUTCOMES.get(expected, set()) else [f"outcome {outcome}, expected {expected}"]
    shown = {c.get("node_key") for c in trace.get("cited") or []}
    shown |= {p.get("node_key") for p in trace.get("answer_parts") or [] if p.get("kind") == "quote"}
    problems += [f"required node not cited: {k}" for k in row.get("required_nodes") or [] if k not in shown]
    return problems


def signature(result: dict) -> tuple:
    trace = result.get("trace") or {}
    cited = sorted(c.get("node_key", "") for c in trace.get("cited") or [])
    return trace.get("outcome"), tuple(cited), result.get("answer", "")


def stability(rounds: list[list[dict]]) -> list[str]:
    """The ids of the questions whose outcome, cited nodes or answer text differ between rounds."""
    by_id: dict[str, set] = {}
    for results in rounds:
        for result in results:
            by_id.setdefault(result["id"], set()).add(signature(result))
    return sorted(i for i, seen in by_id.items() if len(seen) > 1)


def load_key(state: dict, state_path: pathlib.Path) -> str:
    if state.get("app_id") in PROTECTED_APPS:
        raise SystemExit("refused: the state names one of the running apps")
    key_file = pathlib.Path(state["key_file"])
    key_file = key_file if key_file.is_absolute() else (state_path.parent / key_file).resolve()
    data = json.loads(key_file.read_text(encoding="utf-8"))
    if data.get("app_id") in PROTECTED_APPS or (state.get("app_id") and data.get("app_id") not in (None, state["app_id"])):
        raise SystemExit("refused: the key file does not belong to the test app of the state")
    return data["token"]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--questions", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--check-stable", action="store_true")
    parser.add_argument("--user", default="legal-eval")
    parser.add_argument("--state", default=str(STATE))
    args = parser.parse_args(argv)
    state_path = pathlib.Path(args.state)
    state = json.loads(state_path.read_text(encoding="utf-8"))
    key = load_key(state, state_path)
    client = Client(state.get("base") or "http://localhost:8000", key, user=args.user)
    rows = [json.loads(line) for line in pathlib.Path(args.questions).read_text(encoding="utf-8").splitlines() if line.strip()]
    rounds = []
    for n in range(args.repeat):
        rounds.append(client.run(rows))
        print(f"round {n + 1}/{args.repeat}: {len(rows)} questions")
    unstable = stability(rounds) if args.check_stable else []
    seconds = [t["seconds"] for results in rounds for r in results for t in r["turns"]]
    summary = {"app_id": state.get("app_id"), "user": args.user, "rounds": args.repeat, "questions": len(rows),
               "mean_seconds": round(sum(seconds) / len(seconds), 2) if seconds else None,
               "errors": sum(1 for results in rounds for r in results for t in r["turns"] if t["status"] != 200 or t.get("trace") is None)}
    if args.check_stable:
        summary["unstable"] = unstable
    if any(r.get("expected") for r in rows):
        failed = sorted({res["id"] for results in rounds for row, res in zip(rows, results, strict=True) if behaviour_problems(row, res)})
        answers = [res for results in rounds for row, res in zip(rows, results, strict=True) if row.get("expected") == "answer"]
        summary["behaviour_failed"] = failed
        summary["quote_only"] = f"{sum(1 for r in answers if (r.get('trace') or {}).get('outcome') == 'quote_only')}/{len(answers)}"
        for results in rounds:
            for row, res in zip(rows, results, strict=True):
                res["behaviour_problems"] = behaviour_problems(row, res)
    text = json.dumps({**summary, "results": rounds}, ensure_ascii=False, indent=2)
    pathlib.Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 1 if summary["errors"] or unstable or summary.get("behaviour_failed") else 0


if __name__ == "__main__":
    sys.exit(main())
