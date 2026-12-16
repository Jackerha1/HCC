"""Measure legal.search on the legal test knowledge base of the pilot (real search: Weaviate, embedding, rerank).

usage (from HCC/HCC):
    python3 -I scripts/legal-evidence-recall.py --gold eval/gold-legal/dev-questions.jsonl [--out result.json]
    python3 -I scripts/legal-evidence-recall.py --self-recall 200 [--seed 1] [--out result.json]

--gold: every question runs through the management command legal_search (as a service API call: the question's ask
date, the waiting revision), with an empty understanding unless the question carries one (the rewritten question is the
question itself: a lower bound). It checks:
  - "answer" / "answer_conditional": status found; every required node of the question is in the evidence; no node
    the answer would be made to state lies outside the allowed set (a required node whose origin is a node of the
    question's allowed set); "answer_conditional" also needs the conditional flag; `as_of` when the question gives it;
  - "ask_subject": status ask_subject; "refuse": status nothing;
  - "not_in_force": status not_in_force, and the answer quotes the text of every required node (the effect rule).
An allowed entry names a node and everything below it ("168/2024/NĐ-CP#D7" covers "168/2024/NĐ-CP#D7.K2.h").

--self-recall N: an index check, not an acceptance test. It samples N nodes whose search text (the child chunk) is
unique in the knowledge base revision, searches with that text and checks the node is among the first 5 results.

Exits 1 when a question or a sampled node fails. Each legal_search run keeps an answer trace on the pilot.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PILOT = HERE.parent / "pilot-stack" / "pilot-stack.sh"
TEST_KB = "23bf6f43-8d8b-4d3d-945b-022efb4fe7cf"
REAL_KB = "c996d17c-dbf7-47ee-a316-49932bba2ca3"

# Runs inside the pilot backend (manage.py shell -c); reads LEGAL_RECALL_IN, writes LEGAL_RECALL_OUT.
GOLD_PROGRAM = r"""
import io, json, os
from django.core.management import call_command
from apps.datasets.models import Dataset
from apps.legal import retrieval

job = json.load(open(os.environ["LEGAL_RECALL_IN"], encoding="utf-8"))
dataset = Dataset.objects.get(id=job["dataset"])
view = retrieval.View(dataset, retrieval._revision(job["dataset"], "candidate"))
out = []
for row in job["questions"]:
    args = ["legal_search", "--dataset", job["dataset"], "--question", row["question"], "--ask-date", row["ask_date"],
            "--revision", "candidate"]
    if row.get("understanding"):
        args += ["--understanding", row["understanding"]]
    if row.get("history"):
        args += ["--history", *row["history"]]
    buffer = io.StringIO()
    try:
        call_command(*args, stdout=buffer)
    except Exception as exc:  # a failed search is reported for this question; the others still run
        out.append({"error": f"{type(exc).__name__}: {str(exc)[:400]}"})
        continue
    result = json.loads(buffer.getvalue())
    result["gold_texts"] = {k: view.nodes[k].text for k in row["required_nodes"] if k in view.nodes}
    out.append(result)
json.dump(out, open(os.environ["LEGAL_RECALL_OUT"], "w", encoding="utf-8"), ensure_ascii=False)
"""

SELF_PROGRAM = r"""
import json, os, random
from collections import Counter
from apps.datasets.models import ChildChunk, Dataset
from apps.legal import retrieval

job = json.load(open(os.environ["LEGAL_RECALL_IN"], encoding="utf-8"))
dataset = Dataset.objects.get(id=job["dataset"])
view = retrieval.View(dataset, retrieval._revision(job["dataset"], "candidate"))
document_ids = sorted(str(v.kb_document_id) for v in view.versions.values() if v.kb_document_id)
chunks = dict(ChildChunk.objects.filter(id__in=[n.chunk_id for n in view.nodes.values() if n.chunk_id]).values_list("id", "content"))
texts = {k: chunks[n.chunk_id] for k, n in view.nodes.items() if n.chunk_id in chunks}
seen = Counter(" ".join(t.split()) for t in texts.values())
unique = sorted(k for k, t in texts.items() if seen[" ".join(t.split())] == 1)
sample = random.Random(job["seed"]).sample(unique, min(job["n"], len(unique)))
out = {"nodes_with_chunk": len(texts), "unique": len(unique), "rows": []}
for key in sample:
    ranked = retrieval._nodes_of_hits(view, retrieval._retrieve(dataset, texts[key], 5, document_ids))
    top = [k for k, _ in ranked[:5]]
    out["rows"].append({"key": key, "found": key in top, "rank": top.index(key) + 1 if key in top else None, "top": ranked[:5]})
json.dump(out, open(os.environ["LEGAL_RECALL_OUT"], "w", encoding="utf-8"), ensure_ascii=False)
"""


def run_on_pilot(program: str, job: dict) -> object:
    with tempfile.TemporaryDirectory() as tmp:
        source, target = Path(tmp) / "in.json", Path(tmp) / "out.json"
        source.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        env = {**os.environ, "LEGAL_RECALL_IN": str(source), "LEGAL_RECALL_OUT": str(target)}
        done = subprocess.run([str(PILOT), "manage", "shell", "-c", program], env=env, capture_output=True, text=True, check=False)
        if done.returncode != 0 or not target.exists():
            sys.exit(f"pilot command failed ({done.returncode}):\n{done.stderr[-3000:]}")
        return json.loads(target.read_text(encoding="utf-8"))


def covered(key: str, prefixes: list[str]) -> bool:
    return any(key == p or key.startswith(p + ".") for p in prefixes)


def check(row: dict, result: dict) -> list[str]:
    expected, status, problems = row["expected"], result["status"], []
    if expected in ("answer", "answer_conditional"):
        if status != "found":
            return [f"status {status} ({result.get('reason') or ''}), expected found"]
        keys = {i["key"] for i in result["items"]}
        problems += [f"missing {k}" for k in row["required_nodes"] if k not in keys]
        allowed = row["allowed_nodes"] + row["required_nodes"]
        for item in result["items"]:
            if item["required"] and covered(item["origin"], allowed) and not covered(item["key"], allowed):
                problems.append(f"required outside the allowed set: {item['key']} (via {item['via']} from {item['origin']})")
        if expected == "answer_conditional" and not result["conditional"]:
            problems.append("not conditional")
    elif expected == "ask_subject":
        if status != "ask_subject":
            problems.append(f"status {status} ({result.get('reason') or ''}), expected ask_subject")
    elif expected == "refuse":
        if status != "nothing":
            problems.append(f"status {status}, expected nothing")
    elif expected == "not_in_force":
        if status != "not_in_force":
            problems.append(f"status {status} ({result.get('reason') or ''}), expected not_in_force")
        else:
            answer = " ".join((result.get("direct_answer") or "").split())
            for key in row["required_nodes"]:
                text = " ".join((result["gold_texts"].get(key) or "").split())
                if not text or text not in answer:
                    problems.append(f"rule text of {key} not quoted")
    else:
        problems.append(f"unknown expected {expected}")
    if row.get("as_of") and result["as_of"] != row["as_of"]:
        problems.append(f"as_of {result['as_of']}, expected {row['as_of']}")
    return problems


def gold(args) -> int:
    rows = [json.loads(line) for line in Path(args.gold).read_text(encoding="utf-8").splitlines() if line.strip()]
    results = run_on_pilot(GOLD_PROGRAM, {"dataset": args.dataset, "questions": rows})
    report, failed = [], 0
    for row, result in zip(rows, results, strict=True):
        if "error" in result:
            failed += 1
            print(f"{row['id']}  ERR   {row['expected']:<18} {'':<13} {row['question'][:70]}\n        {result['error'][:300]}")
            report.append({"id": row["id"], "expected": row["expected"], "ok": False, "problems": [result["error"]]})
            continue
        problems = check(row, result)
        failed += bool(problems)
        print(f"{row['id']}  {'ok  ' if not problems else 'FAIL'}  {row['expected']:<18} {result['status']:<13} {row['question'][:70]}")
        for problem in problems:
            print(f"        {problem}")
        report.append({"id": row["id"], "expected": row["expected"], "ok": not problems, "problems": problems,
                       "status": result["status"], "reason": result.get("reason"), "as_of": result["as_of"],
                       "conditional": result["conditional"], "trace_id": result["trace_id"], "matched": result["matched"],
                       "items": result["items"], "candidates": result["candidates"][:10], "kb_revision": result["kb_revision"]})
    by_kind: dict[str, list[int]] = {}
    for entry in report:
        by_kind.setdefault(entry["expected"], [0, 0])[0] += entry["ok"]
        by_kind[entry["expected"]][1] += 1
    summary = {kind: f"{ok}/{total}" for kind, (ok, total) in sorted(by_kind.items())}
    print(f"\n{len(rows) - failed}/{len(rows)} ok  " + "  ".join(f"{k} {v}" for k, v in summary.items()))
    if args.out:
        Path(args.out).write_text(json.dumps({"gold": args.gold, "dataset": args.dataset, "summary": summary, "rows": report},
                                             ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if failed else 0


def self_recall(args) -> int:
    result = run_on_pilot(SELF_PROGRAM, {"dataset": args.dataset, "n": args.self_recall, "seed": args.seed})
    misses = [r for r in result["rows"] if not r["found"]]
    ranks: dict[object, int] = {}
    for r in result["rows"]:
        ranks[r["rank"]] = ranks.get(r["rank"], 0) + 1
    print(f"nodes with a chunk {result['nodes_with_chunk']}, unique search text {result['unique']}, sampled {len(result['rows'])}")
    print("rank: " + "  ".join(f"{k}={v}" for k, v in sorted(ranks.items(), key=lambda p: (p[0] is None, p[0] or 0))))
    for miss in misses:
        print(f"MISS {miss['key']}  top: " + ", ".join(f"{k} {s:.3f}" for k, s in miss["top"]))
    print(f"\n{len(result['rows']) - len(misses)}/{len(result['rows'])} found in the first 5")
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if misses else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--gold")
    parser.add_argument("--self-recall", type=int, default=0)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--dataset", default=TEST_KB)
    parser.add_argument("--out")
    args = parser.parse_args()
    if args.dataset == REAL_KB:
        sys.exit("refused: this is the real knowledge base")
    if bool(args.gold) == bool(args.self_recall):
        parser.error("give --gold or --self-recall")
    return gold(args) if args.gold else self_recall(args)


if __name__ == "__main__":
    sys.exit(main())
