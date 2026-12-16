"""Three fixed questions to each real app on the pilot, after every restart of the pilot backend: the backend serves the
real apps while its code changes, and a fingerprint of the data cannot show that they still answer.

usage (from HCC/HCC):
    python3 -I scripts/pilot-smoke.py --out eval/gold-legal/baseline-smoke.json
    python3 -I scripts/pilot-smoke.py --compare eval/gold-legal/baseline-smoke.json

Each question goes through the Service API in blocking mode as user `legal-smoke`, and only three things are checked:
HTTP 200, a non-empty answer, and a source in the answer (a cited article or act number, or retriever resources). The
result file keeps only pass or fail per check. --compare exits 1 when a check that passed in the baseline fails now.
The app keys are read from hcc_pilot into memory and never printed; nothing in an app or knowledge base is changed: the
conversations of `legal-smoke` are the only trace.
"""

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

PG = "hcc-dev-postgres-1"
DATABASE = "hcc_pilot"
BASE = "http://localhost:8000"
USER = "legal-smoke"
APPS = {
    "8acfa7d5-7e4d-41fd-bdcd-ead596204f7e": [
        "Lệ phí đổi giấy phép lái xe là bao nhiêu tiền?",
        "Tôi có bằng lái của Mỹ, muốn đổi sang bằng lái Việt Nam thì làm thế nào?",
        "Bằng lái xe hạng C có thời hạn sử dụng bao lâu?",
    ],
    "860ac60f-c62d-4302-9a49-bd35b12b3371": [
        "Bằng lái xe hạng C có thời hạn sử dụng bao lâu?",
        "Bao nhiêu tuổi thì được cấp bằng lái xe hạng CE?",
        "Giấy phép lái xe quốc tế có thời hạn tối đa bao lâu?",
    ],
}
SOURCE = re.compile(r"Điều\s+\d+|\b\d+/\d{4}/[A-ZĐ]", re.IGNORECASE)
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def app_key(app_id: str) -> str:
    if not UUID.match(app_id):
        raise ValueError("bad app id")
    sql = f"select token from api_tokens where app_id = '{app_id}' and type = 'app' order by created_at limit 1"
    out = subprocess.run(
        ["docker", "exec", PG, "psql", "-U", "postgres", "-d", DATABASE, "-At", "-c", sql], capture_output=True, text=True, check=True
    ).stdout.strip()
    if not out:
        raise RuntimeError(f"app {app_id} has no Service API key")
    return out


def ask(key: str, query: str) -> dict:
    body = {"inputs": {}, "query": query, "response_mode": "blocking", "user": USER, "conversation_id": ""}
    request = urllib.request.Request(
        f"{BASE}/v1/chat-messages",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            status, data = response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        status, data = exc.code, {}
    except (urllib.error.URLError, TimeoutError) as exc:
        return {"http_200": False, "answer": False, "source": False, "seconds": round(time.time() - started, 1), "error": str(exc)[:200]}
    answer = (data.get("answer") or "").strip()
    resources = (data.get("metadata") or {}).get("retriever_resources") or []
    return {
        "http_200": status == 200,
        "answer": bool(answer),
        "source": bool(SOURCE.search(answer) or resources),
        "seconds": round(time.time() - started, 1),
    }


def run() -> dict:
    results = {}
    for app_id, questions in APPS.items():
        key = app_key(app_id)
        results[app_id] = []
        for question in questions:
            outcome = ask(key, question)
            results[app_id].append({"question": question, **outcome})
            checks = " ".join(f"{name}={'ok' if outcome[name] else 'FAIL'}" for name in ("http_200", "answer", "source"))
            print(f"{app_id[:8]} {outcome['seconds']:>6}s {checks}  {question}")
    return results


def compare(baseline: dict, now: dict) -> list[str]:
    failures = []
    for app_id, before in baseline.items():
        for old, new in zip(before, now.get(app_id, []), strict=False):
            failures += [
                f"{app_id[:8]} {name} passed in the baseline, fails now: {old['question']}"
                for name in ("http_200", "answer", "source")
                if old[name] and not new[name]
            ]
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out")
    group.add_argument("--compare")
    args = parser.parse_args()
    now = run()
    if args.out:
        kept = {a: [{k: r[k] for k in ("question", "http_200", "answer", "source")} for r in rs] for a, rs in now.items()}
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(kept, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print(f"wrote {args.out}")
        return 0
    with open(args.compare, encoding="utf-8") as fh:
        baseline = json.load(fh)
    failures = compare(baseline, now)
    for line in failures:
        print(f"FAIL {line}")
    print("smoke: as the baseline" if not failures else f"smoke: {len(failures)} checks fail")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
