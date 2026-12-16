"""Ask a Dify chat app a question set and grade the answers against the source text.

usage: python3 -I run-chatbot-eval.py --key-file KEY.json --questions ../eval/questions-30.json
           [--base http://localhost] [--out results.json] [--only 3,17,20]

KEY.json is the JSON returned by POST /console/api/apps/<id>/api-keys ({"token": "app-..."}).
Question file format: see ../eval/questions-30.json. Every group in "must" needs one matching
alternative (case-insensitive substring, or a regex when prefixed with "re:"); nothing in
"must_not" may match. A question with several turns runs them in one conversation and passes
only when every turn passes.

A turn with a "form" key runs in streaming mode and checks the human-input form the chatflow shows:
"form" is the id of the human-input node expected to pause the run, or null when no form may show.
With "answers" ({field: option, an option given by the start of its text}) and "action", the form
is submitted through the Service API and the turn is graded on the answer of the resumed run, read
from /v1/workflow/<run_id>/events (opened before the form is sent) or, when the run ended first, from the saved
message; otherwise on the text streamed before the form.
"ROUTE" counts the turns whose form showed (or did not) as expected.
"""

import argparse
import json
import re
import time
import unicodedata
import urllib.error
import urllib.request as u


def norm(text):
    text = unicodedata.normalize("NFC", text or "").replace(" ", " ")
    return re.sub(r"\s+", " ", text).lower()


# a pattern that starts with a number ("5 ngày", "re:\\b0?5 ngày") matches only where a number starts: not inside "15" or "2,5"
NUMBER_START = re.compile(r"^(?:\\b|\^|\(\?:|\()*(?:\d|\\d|\[\d)")


def _starts_a_number(text, at):
    return re.search(r"\d[.,]?$", text[:at]) is None


def matches(alt, text):
    if alt.startswith("re:"):
        pattern = alt[3:]
        found = list(re.finditer(pattern, text))
        if NUMBER_START.match(pattern):
            return any(_starts_a_number(text, m.start()) for m in found)
        return bool(found)
    needle = norm(alt)
    if not needle[:1].isdigit():
        return needle in text
    return any(_starts_a_number(text, m.start()) for m in re.finditer(re.escape(needle), text))


def grade(turn, answer):
    low = norm(answer)
    missing = [g for g in turn["must"] if not any(matches(a, low) for a in g)]
    wrong = [b for b in turn.get("must_not", []) if matches(b, low)]
    return missing, wrong


def with_retries(call, attempts=6):
    for i in range(attempts):
        try:
            return call()
        except (urllib.error.URLError, ConnectionError, TimeoutError) as exc:
            detail = exc.read().decode(errors="replace")[:300] if isinstance(exc, urllib.error.HTTPError) else ""
            if isinstance(exc, urllib.error.HTTPError) and exc.code < 500 and exc.code != 429:
                raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc
            wait = 15 * (i + 1)
            print(f"    retry {i + 1}/{attempts} after error ({exc}); sleeping {wait}s")
            time.sleep(wait)
    raise RuntimeError("the app did not answer after retries")


def read_stream(resp):
    """Answer text, form, ids and sources of an SSE response of a chat app."""
    out = {"answer": "", "form": None, "sources": [], "error": None}
    for raw in resp:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        try:
            e = json.loads(line[5:].strip())
        except json.JSONDecodeError:
            continue
        for k in ("conversation_id", "message_id", "workflow_run_id"):
            out[k] = e.get(k) or out.get(k)
        name = e.get("event")
        if name == "message":
            out["answer"] += e.get("answer") or ""
        elif name == "message_replace":
            out["answer"] = e.get("answer") or ""
        elif name == "message_end":
            out["sources"] = sorted({r.get("document_name", "") for r in
                                     ((e.get("metadata") or {}).get("retriever_resources") or [])})
        elif name == "human_input_required":
            out["form"] = e.get("data") or {}
        elif name == "error":
            out["error"] = e.get("message") or e.get("code")
    return out


def ask_stream(base, key, query, conversation_id):
    body = {"inputs": {}, "query": query, "response_mode": "streaming", "user": "eval",
            "conversation_id": conversation_id or ""}
    req = u.Request(f"{base}/v1/chat-messages", data=json.dumps(body).encode(),
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    return with_retries(lambda: read_stream(u.urlopen(req, timeout=600)))


def submit_form(base, key, form, answers, action):
    """Submit a paused form; each answer names an option by the start of its text."""
    values = {}
    for field in form.get("inputs") or []:
        name = field["output_variable_name"]
        if name not in answers:
            continue
        options = (field.get("option_source") or {}).get("value") or []
        found = [o for o in options if norm(o).startswith(norm(answers[name]))] if options else [answers[name]]
        if len(found) != 1:
            raise RuntimeError(f"answer {answers[name]!r} for {name} matches {len(found)} options")
        values[name] = found[0]
    body = {"inputs": values, "action": action, "user": "eval"}
    req = u.Request(f"{base}/v1/form/human_input/{form['form_token']}", data=json.dumps(body).encode(),
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    u.urlopen(req, timeout=60).read()


def events(base, key, run_id):
    """The open event stream of a paused run. Opened before the form is sent: a run that has already finished
    answers with a single workflow_finished event, as Dify does, so a fast branch would be missed."""
    req = u.Request(f"{base}/v1/workflow/{run_id}/events?user=eval", headers={"Authorization": f"Bearer {key}"})
    return u.urlopen(req, timeout=600)


def stored_answer(base, key, conversation_id, message_id):
    """The answer of a message as saved, once its run is over."""
    req = u.Request(f"{base}/v1/messages?user=eval&limit=20&conversation_id={conversation_id}",
                    headers={"Authorization": f"Bearer {key}"})
    rows = json.loads(u.urlopen(req, timeout=60).read()).get("data") or []
    row = next((m for m in rows if m.get("id") == message_id), None)
    sources = sorted({r.get("document_name", "") for r in (row or {}).get("retriever_resources") or []})
    return (row or {}).get("answer") or "", sources


def form_turn(base, key, turn, conv):
    """Run a turn that may show a form; returns the answer graded, what showed, ids and sources."""
    d = ask_stream(base, key, turn["q"], conv)
    form = d["form"]
    shown = form.get("node_id") if form else None
    out = {"conversation_id": d.get("conversation_id"), "answer": d["answer"], "form_shown": shown,
           "route_ok": shown == turn["form"], "sources": d["sources"], "error": d["error"]}
    if form and turn.get("answers") is not None and shown == turn["form"]:
        try:
            stream = events(base, key, d.get("workflow_run_id"))
            submit_form(base, key, form, turn["answers"], turn.get("action"))
            after = read_stream(stream)
            if not after["answer"] and not after["error"]:
                after["answer"], after["sources"] = stored_answer(base, key, d.get("conversation_id"), d.get("message_id"))
            out.update(answer=after["answer"], sources=after["sources"], error=after["error"])
        except (urllib.error.URLError, RuntimeError) as exc:
            detail = exc.read().decode(errors="replace")[:200] if isinstance(exc, urllib.error.HTTPError) else ""
            out.update(answer="", error=f"form submit or resume failed: {exc} {detail}".strip())
    return out


def ask(base, key, query, conversation_id, attempts=6):
    body = {"inputs": {}, "query": query, "response_mode": "blocking", "user": "eval",
            "conversation_id": conversation_id or ""}
    req = u.Request(f"{base}/v1/chat-messages", data=json.dumps(body).encode(),
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    return with_retries(lambda: json.load(u.urlopen(req, timeout=600)), attempts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--questions", required=True)
    ap.add_argument("--base", default="http://localhost")
    ap.add_argument("--out")
    ap.add_argument("--only", help="comma-separated question ids")
    args = ap.parse_args()

    key = json.load(open(args.key_file))["token"]
    questions = json.load(open(args.questions, encoding="utf-8"))["questions"]
    if args.only:
        wanted = {int(x) for x in args.only.split(",")}
        questions = [q for q in questions if q["id"] in wanted]

    results, passed, routes = [], 0, []
    for q in questions:
        conv, turns_out, ok_all = None, [], True
        for turn in q["turns"]:
            started = time.time()
            extra = {}
            if "form" in turn:
                d = form_turn(args.base, key, turn, conv)
                answer, docs = d["answer"], d["sources"]
                extra = {"form_expected": turn["form"], "form_shown": d["form_shown"], "route_ok": d["route_ok"]}
                if d["error"]:
                    extra["error"] = d["error"]
                routes.append(d["route_ok"])
            else:
                d = ask(args.base, key, turn["q"], conv)
                answer = d.get("answer", "")
                docs = sorted({r.get("document_name", "") for r in
                               (d.get("metadata", {}).get("retriever_resources") or [])})
            conv = d.get("conversation_id")
            missing, wrong = grade(turn, answer)
            ok = not missing and not wrong and extra.get("route_ok", True) and not extra.get("error")
            ok_all &= ok
            turns_out.append({"q": turn["q"], "answer": answer, "ok": ok, "missing": missing,
                              "wrong": wrong, "seconds": round(time.time() - started, 1),
                              "sources": docs, **extra})
        passed += ok_all
        results.append({"id": q["id"], "ok": ok_all, "turns": turns_out})
        print(f"### {q['id']}. {'PASS' if ok_all else 'FAIL'} "
              f"({sum(t['seconds'] for t in turns_out):.1f}s) {q['turns'][-1]['q']}")
        for t in turns_out:
            if "route_ok" in t and not t["route_ok"]:
                print(f"    form expected {t['form_expected']!r}, shown {t['form_shown']!r}")
            if t.get("error"):
                print(f"    error: {t['error']}")
            if t["missing"]:
                print(f"    missing: {t['missing']}")
            if t["wrong"]:
                print(f"    should not contain: {t['wrong']}")
        summary = {"passed": passed, "total": len(results), "results": results}
        if routes:
            summary["route"] = {"ok": sum(routes), "total": len(routes)}
        if args.out:
            json.dump(summary, open(args.out, "w"), ensure_ascii=False, indent=1)
    if routes:
        print(f"ROUTE: {sum(routes)}/{len(routes)} turns showed the expected form (or none)")
    print(f"RESULT: {passed}/{len(questions)} passed")


if __name__ == "__main__":
    main()
