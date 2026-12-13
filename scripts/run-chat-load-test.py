"""Load test of a chat app through the Service API: N chat sessions at once, each asking its questions in one
conversation (streaming), the time to the first answer token measured for every turn.

usage: python3 -I run-chat-load-test.py --key-file KEY.json --questions ../eval/questions-8-golden.json
           [--base http://localhost:8000] [--sessions 20] [--turns 2] [--limit 3.0] [--out results.json]

KEY.json is the JSON returned by POST /console/api/apps/<id>/api-keys ({"token": "app-..."}). Session i asks the
questions i, i+1, ... (round robin over the question file, first turn of each). All sessions start together (a
barrier). First token = the first `message`/`agent_message` event carrying answer text; the turn's time counts from
sending the request. Passes when every turn answered without error and the slowest first token is within --limit
seconds. Exit code 0 on pass, 1 otherwise.
"""

import argparse
import json
import statistics
import threading
import time
import urllib.error
import urllib.request as u


def ask(base, key, user, query, conversation_id):
    body = {"inputs": {}, "query": query, "response_mode": "streaming", "user": user, "conversation_id": conversation_id or ""}
    req = u.Request(f"{base}/v1/chat-messages", data=json.dumps(body).encode(),
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    start = time.monotonic()
    first, answer, conversation, error = None, [], conversation_id, None
    try:
        with u.urlopen(req, timeout=600) as resp:
            for raw in resp:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                try:
                    event = json.loads(line[5:].strip())
                except ValueError:
                    continue
                kind = event.get("event")
                conversation = event.get("conversation_id") or conversation
                if kind in ("message", "agent_message") and event.get("answer"):
                    if first is None:
                        first = time.monotonic() - start
                    answer.append(event["answer"])
                elif kind == "error":
                    error = f"{event.get('code')}: {event.get('message')}"
                elif kind == "message_end":
                    break
    except urllib.error.HTTPError as exc:
        error = f"HTTP {exc.code}: {exc.read().decode(errors='replace')[:300]}"
    except (urllib.error.URLError, ConnectionError, TimeoutError) as exc:
        error = f"{type(exc).__name__}: {exc}"
    total = time.monotonic() - start
    if first is None and error is None:
        error = "no answer text in the stream"
    return {"first_token": first, "total": total, "answer_chars": len("".join(answer)), "conversation_id": conversation,
            "error": error}


def session(index, args, key, questions, barrier, out):
    barrier.wait()
    conversation, turns = None, []
    for turn in range(args.turns):
        query = questions[(index + turn) % len(questions)]
        result = ask(args.base, key, f"load-{index:02d}", query, conversation)
        result.update(session=index, turn=turn, query=query)
        conversation = result["conversation_id"]
        turns.append(result)
        if result["error"]:
            break
    out[index] = turns


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--questions", required=True)
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--sessions", type=int, default=20)
    ap.add_argument("--turns", type=int, default=2)
    ap.add_argument("--limit", type=float, default=3.0, help="slowest first token allowed, in seconds")
    ap.add_argument("--out")
    args = ap.parse_args()
    key = json.load(open(args.key_file))["token"]
    questions = [q["turns"][0]["q"] for q in json.load(open(args.questions))["questions"]]

    barrier = threading.Barrier(args.sessions)
    out: dict[int, list] = {}
    threads = [threading.Thread(target=session, args=(i, args, key, questions, barrier, out)) for i in range(args.sessions)]
    started = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall = time.monotonic() - started

    turns = [t for i in sorted(out) for t in out[i]]
    errors = [t for t in turns if t["error"]]
    firsts = sorted(t["first_token"] for t in turns if t["first_token"] is not None)
    totals = sorted(t["total"] for t in turns if not t["error"])

    def pct(values, p):
        return values[min(len(values) - 1, int(round(p / 100 * (len(values) - 1))))] if values else None

    summary = {
        "base": args.base, "sessions": args.sessions, "turns_per_session": args.turns, "turns": len(turns),
        "errors": len(errors), "wall_seconds": round(wall, 2), "limit_seconds": args.limit,
        "first_token": {"min": firsts[0] if firsts else None, "p50": statistics.median(firsts) if firsts else None,
                        "p95": pct(firsts, 95), "max": firsts[-1] if firsts else None},
        "total": {"p50": statistics.median(totals) if totals else None, "p95": pct(totals, 95),
                  "max": totals[-1] if totals else None},
    }
    summary["pass"] = not errors and bool(firsts) and len(firsts) == args.sessions * args.turns and firsts[-1] <= args.limit
    print(f"{args.sessions} sessions x {args.turns} turns against {args.base}: {len(turns)} turns, {len(errors)} errors, "
          f"wall {wall:.1f}s")
    if firsts:
        f = summary["first_token"]
        print(f"first token: min {f['min']:.2f}s  p50 {f['p50']:.2f}s  p95 {f['p95']:.2f}s  max {f['max']:.2f}s  (limit {args.limit}s)")
    if totals:
        t = summary["total"]
        print(f"whole answer: p50 {t['p50']:.1f}s  p95 {t['p95']:.1f}s  max {t['max']:.1f}s")
    for e in errors[:10]:
        print(f"  session {e['session']} turn {e['turn']}: {e['error']}")
    print("PASS" if summary["pass"] else "FAIL")
    if args.out:
        with open(args.out, "w") as fh:
            json.dump({"summary": summary, "turns": turns}, fh, ensure_ascii=False, indent=2)
    raise SystemExit(0 if summary["pass"] else 1)


if __name__ == "__main__":
    main()
