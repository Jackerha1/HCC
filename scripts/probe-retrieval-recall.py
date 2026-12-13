"""Measure the retrieval layer alone: is the chunk holding each answer among the top results?

usage: DIFY_EMAIL=... DIFY_PASSWORD=... python3 -I probe-retrieval-recall.py --dataset ID \
           --questions ../eval/questions-30.json [--top-k 6] [--out recall.json]

Uses the console hit-testing API with the dataset's own retrieval settings (hybrid + rerank) and
checks whether any returned chunk contains every "anchor" of the question (the anchors are the
answer facts in the question's "must" groups; citations such as "điều 7" or "79/2024" are left out).
"""

import argparse
import base64
import http.cookiejar
import json
import os
import re
import urllib.request


def console(base):
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def call(method, path, body=None):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                     method=method, headers={"Content-Type": "application/json",
                                                             "X-CSRF-Token": next((c.value for c in jar if "csrf" in c.name), "")})
        with opener.open(req, timeout=120) as resp:
            raw = resp.read()
        return json.loads(raw) if raw else {}

    call("POST", "/console/api/login", {"email": os.environ["DIFY_EMAIL"], "remember_me": True,
                                        "password": base64.b64encode(os.environ["DIFY_PASSWORD"].encode()).decode()})
    return call


RE_CITATION = re.compile(r"^(điều \d|\d+\.\d|\d+/\d{4})")  # "điều 7", "2.1.3", "79/2024"
RE_AMOUNT = re.compile(r"^\d{1,3}(\.\d{3})+$")  # "70.000", "3.500": an answer fact, not a citation


def anchors(turn):
    out = []
    for group in turn["must"]:
        alts = [a for a in group if RE_AMOUNT.match(a) or not RE_CITATION.match(a)]
        if alts:
            out.append(alts)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--questions", required=True)
    ap.add_argument("--top-k", type=int, default=6)
    ap.add_argument("--base", default="http://localhost")
    ap.add_argument("--out")
    args = ap.parse_args()
    call = console(args.base)
    ds = call("GET", f"/console/api/datasets/{args.dataset}")
    retrieval_model = dict(ds["retrieval_model_dict"], top_k=args.top_k)
    rows, hits = [], 0
    for q in json.load(open(args.questions, encoding="utf-8"))["questions"]:
        turn = q["turns"][-1] if len(q["turns"]) == 1 else q["turns"][0]
        groups = anchors(turn)
        res = call("POST", f"/console/api/datasets/{args.dataset}/hit-testing",
                   {"query": turn["q"], "retrieval_model": retrieval_model}).get("records", [])
        found_rank = None
        for rank, r in enumerate(res, 1):
            content = (r.get("segment") or {}).get("content", "").lower()
            if groups and all(any((re.search(a[3:], content) if a.startswith("re:") else a.lower() in content)
                                  for a in g) for g in groups):
                found_rank = rank
                break
        docs = [(r.get("segment") or {}).get("document", {}).get("name", "")[:28] for r in res]
        refuse = q["type"] == "từ chối"
        ok = refuse or found_rank is not None
        hits += ok
        rows.append({"id": q["id"], "ok": ok, "rank": found_rank, "docs": docs})
        print(f"{q['id']:>2} {'OK ' if ok else 'MISS'} rank={found_rank} {q['source']}  <- {docs[:3]}")
    print(f"RECALL@{args.top_k}: {hits}/{len(rows)}")
    if args.out:
        json.dump(rows, open(args.out, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
