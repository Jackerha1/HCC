"""Checks of scripts/legal_eval_client.py against a fake HCC service API (standard library only).

usage: python3 -I scripts/test-legal-eval-client.py      (prints one line per check, exits 1 when one fails)
"""

import importlib.util
import io
import json
import pathlib
import sys
import tempfile
import threading
import uuid
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
KEY = "app-test-key-0123456789"
REAL_APP = "8acfa7d5-7e4d-41fd-bdcd-ead596204f7e"
FAILED = []


def check(name, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


spec = importlib.util.spec_from_file_location("legal_eval_client", HERE / "legal_eval_client.py")
client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client)


class Fake:
    """The service API: chat messages (blocking) and legal traces, keeping every request it got."""

    def __init__(self):
        self.requests, self.traces, self.drop_next = [], {}, 0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _reply(self, status, body):
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(("POST", self.path, body, self.headers.get("Authorization")))
                if fake.drop_next:
                    fake.drop_next -= 1
                    self.close_connection = True
                    self.connection.close()  # a network failure: no reply at all
                    return
                message_id = str(uuid.uuid4())
                conversation = body.get("conversation_id") or str(uuid.uuid4())
                fake.traces[message_id] = {"message_id": message_id, "outcome": "answered", "cited": [{"node_key": body["query"]}]}
                self._reply(200, {"answer": f"sai rồi: {body['query']}", "message_id": message_id, "conversation_id": conversation})

            def do_GET(self):
                fake.requests.append(("GET", self.path, None, self.headers.get("Authorization")))
                message_id = self.path.rsplit("/", 1)[-1]
                if message_id in fake.traces:
                    self._reply(200, fake.traces[message_id])
                else:
                    self._reply(404, {"code": "not_found"})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def posts(self):
        return [r for r in self.requests if r[0] == "POST"]


ROWS = [
    {"id": "q1", "question": "Xe máy vượt đèn đỏ bị phạt bao nhiêu?", "ask_date": "2026-10-01", "revision": "candidate"},
    {"id": "q2", "question": "Còn ô tô thì sao?", "ask_date": "2026-09-01", "history": ["Xe máy vượt đèn đỏ bị phạt bao nhiêu?"]},
]


def test_inputs_are_sent():
    fake = Fake()
    runs = client.Client(fake.base, KEY).run(ROWS)
    posts = fake.posts()
    check("inputs: three messages (one earlier turn)", len(posts) == 3, str(len(posts)))
    check("inputs: ask date and revision of each question", posts[0][2]["inputs"] == {"ask_date": "2026-10-01", "kb_revision": "candidate"}
          and posts[2][2]["inputs"] == {"ask_date": "2026-09-01", "kb_revision": "candidate"}, str([p[2]["inputs"] for p in posts]))
    check("inputs: an earlier turn and the question share one conversation", posts[1][2].get("conversation_id", "") == ""
          and posts[2][2]["conversation_id"] == runs[1]["turns"][0]["conversation_id"])
    check("inputs: blocking mode, user legal-eval by default", all(p[2]["response_mode"] == "blocking" and p[2]["user"] == "legal-eval" for p in posts))
    check("inputs: the app key as bearer token", all(p[3] == f"Bearer {KEY}" for p in fake.requests))
    other = Fake()
    client.Client(other.base, KEY, user="legal-sealed").run(ROWS[:1])
    check("inputs: --user is sent as given", other.posts()[0][2]["user"] == "legal-sealed")
    try:
        client.Client(fake.base, KEY, user="legal-smoke")
        check("inputs: user legal-smoke is refused", False)
    except SystemExit:
        check("inputs: user legal-smoke is refused", True)


def test_trace_is_fetched_per_message():
    fake = Fake()
    runs = client.Client(fake.base, KEY).run(ROWS)
    turns = [t for r in runs for t in r["turns"]]
    check("trace: one trace per message", all(t["trace"]["message_id"] == t["message_id"] for t in turns), str(turns))
    check("trace: the last turn is the question's answer", runs[1]["answer"] == turns[-1]["answer"] and runs[1]["trace"] == turns[-1]["trace"])


def test_retry_only_on_network_errors():
    fake = Fake()
    fake.drop_next = 1
    runs = client.Client(fake.base, KEY, retry_wait=0).run(ROWS[:1])
    check("retry: a dropped connection is sent again", len(fake.posts()) == 2 and runs[0]["answer"].startswith("sai rồi"), str(len(fake.posts())))
    fake = Fake()
    client.Client(fake.base, KEY, retry_wait=0).run(ROWS[:1])
    check("retry: a wrong answer is not sent again", len(fake.posts()) == 1)


def test_refuses_real_apps_and_hides_key():
    fake = Fake()
    with tempfile.TemporaryDirectory() as folder:
        root = pathlib.Path(folder)
        key_file = root / "key.json"
        key_file.write_text(json.dumps({"app_id": "11111111-2222-3333-4444-555555555555", "token": KEY}))
        questions = root / "questions.jsonl"
        questions.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in ROWS), encoding="utf-8")
        state = root / "state.json"
        state.write_text(json.dumps({"app_id": REAL_APP, "key_file": str(key_file), "base": fake.base}))
        try:
            client.main(["--state", str(state), "--questions", str(questions), "--out", str(root / "real.json")])
            check("refuse: a state naming a real app", False)
        except SystemExit as exc:
            check("refuse: a state naming a real app", exc.code not in (0, None) and not fake.requests)
        state.write_text(json.dumps({"app_id": "11111111-2222-3333-4444-555555555555", "key_file": str(key_file), "base": fake.base}))
        out = root / "run.json"
        printed = io.StringIO()
        with redirect_stdout(printed):
            code = client.main(["--state", str(state), "--questions", str(questions), "--out", str(out), "--repeat", "2", "--check-stable"])
        written = out.read_text(encoding="utf-8")
        check("key: the run finishes", code in (0, 1) and json.loads(written)["rounds"] == 2)
        check("key: not in the output file or the printed summary", KEY not in written and KEY not in printed.getvalue())
        check("stable: answers compared across rounds", "unstable" in json.loads(written))


def test_behaviour_is_read_from_the_trace():
    def result(outcome, cited=(), quoted=()):
        parts = [{"kind": "quote", "node_key": k} for k in quoted]
        return {"trace": {"outcome": outcome, "cited": [{"node_key": k} for k in cited], "answer_parts": parts}}

    answer = {"expected": "answer", "required_nodes": ["A", "B"]}
    check("behaviour: answered with every required node", client.behaviour_problems(answer, result("answered", ["A", "B", "C"])) == [])
    check("behaviour: a quote-only answer is the expected behaviour", client.behaviour_problems(answer, result("quote_only", ["A", "B"])) == [])
    check("behaviour: a missing required node", client.behaviour_problems(answer, result("answered", ["A"])) == ["required node not cited: B"])
    check("behaviour: conditions where none are expected",
          client.behaviour_problems(answer, result("answered_with_conditions", ["A", "B"])) == ["outcome answered_with_conditions, expected answer"])
    conditional = {"expected": "answer_conditional", "required_nodes": ["A"]}
    check("behaviour: an answer with conditions", client.behaviour_problems(conditional, result("answered_with_conditions", ["A"])) == [])
    asked = {"expected": "ask_subject", "required_nodes": []}
    check("behaviour: asked back", client.behaviour_problems(asked, result("asked_back")) == [])
    check("behaviour: answered instead of asking back", client.behaviour_problems(asked, result("answered", ["A"])) == ["outcome answered, expected ask_subject"])
    late = {"expected": "not_in_force", "required_nodes": ["E"]}
    check("behaviour: a rule not in force quotes its effect rule", client.behaviour_problems(late, result("not_in_force", quoted=["E"])) == [])
    check("behaviour: refused", client.behaviour_problems({"expected": "refuse"}, result("refused")) == [])
    check("behaviour: no trace", client.behaviour_problems(answer, {"trace": None}) == ["no trace"])
    check("behaviour: a row without an expected behaviour is not read", client.behaviour_problems({}, {"trace": None}) == [])


for test in (test_inputs_are_sent, test_trace_is_fetched_per_message, test_retry_only_on_network_errors, test_refuses_real_apps_and_hides_key,
             test_behaviour_is_read_from_the_trace):
    try:
        test()
    except Exception as exc:  # a broken check is a failed check
        check(test.__name__, False, f"{type(exc).__name__}: {exc}")

print(f"{len(FAILED)} check(s) failed" if FAILED else "all checks passed")
sys.exit(1 if FAILED else 0)
