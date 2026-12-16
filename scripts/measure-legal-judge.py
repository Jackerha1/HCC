"""Measure the optional model judge of the legal chatflow on pairs of a claim and its quotation, some made wrong on
purpose (eval/gold-legal/judge-probe-set.jsonl: 30 right, 30 wrong in six kinds of error, five each).

usage (from HCC/HCC):
    python3 -I scripts/measure-legal-judge.py --set eval/gold-legal/judge-probe-set.jsonl --repeat 3 [--out result.json]
                                              [--provider langgenius/openrouter/openrouter] [--model google/gemma-4-31b-it]
                                              [--limit N]

Each pair is sent alone, in the shape legal.verify gives the judge node (claims_for_judge), with the judge prompt below;
the answer is read by the same parser legal.finalize uses (apps.legal.answer.parse_judge). The model is called inside
the pilot backend (pilot-stack.sh manage shell -c), with the model credentials of the test knowledge base's workspace,
so no key passes through this script.

A wrong pair counts as caught when the judge says "không" or its answer cannot be read (finalize then shows the
quotation alone); a right pair counts as rejected in the same two cases. The judge is enabled in the chatflow only when
every round catches at least 90% of the wrong pairs and rejects at most 10% of the right ones (the threshold of the
plan). Exits 1 when the threshold is not met or a call fails.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PILOT = HERE.parent / "pilot-stack" / "pilot-stack.sh"
TEST_KB = "23bf6f43-8d8b-4d3d-945b-022efb4fe7cf"
CATCH_MIN, REJECT_MAX = 0.90, 0.10

# The prompt of the judge node; the chatflow uses this text word for word.
JUDGE_PROMPT = """Bạn là người kiểm tra. Mỗi mục dưới đây gồm một ý và câu trích nguyên văn của văn bản pháp luật. Chỉ dựa vào câu trích, cho biết ý có suy ra được từ câu trích hay không.
Trả "không" khi ý đảo nghĩa phủ định; bỏ qua hoặc nói ngược ngoại lệ ("trừ trường hợp …"); nói về đối tượng khác với câu trích; dùng đơn vị khác; đảo hay đổi khoảng số; thêm điều kiện mà câu trích không có; hoặc nêu điều câu trích không nói.
Trả "có" khi mọi điều ý nêu đều có trong câu trích (ý được phép nói ít hơn câu trích).
Chỉ trả về một đối tượng JSON: khóa là số thứ tự của ý, giá trị là "có" hoặc "không". Ví dụ: {"1": "có", "2": "không"}"""

# Runs inside the pilot backend; reads LEGAL_JUDGE_IN, writes LEGAL_JUDGE_OUT.
PROGRAM = r"""
import json, os
from graphon.model_runtime.entities.message_entities import SystemPromptMessage, UserPromptMessage
from apps.datasets.models import Dataset
from apps.legal.answer import parse_judge
from apps.workflows.runtime.llm import DaemonLLM

job = json.load(open(os.environ["LEGAL_JUDGE_IN"], encoding="utf-8"))
tenant_id = str(Dataset.objects.get(id=job["dataset"]).tenant_id)
llm = DaemonLLM(tenant_id=tenant_id, app_id=None, user_id=None, provider=job["provider"], model=job["model"])
out = []
for round_ in range(job["repeat"]):
    for pair in job["pairs"]:
        text = f"1. Ý: {pair['claim']}\n   Câu trích: {pair['quote']}"
        row = {"round": round_ + 1, "id": pair["id"]}
        try:
            result = llm.invoke_llm(prompt_messages=[SystemPromptMessage(content=job["prompt"]), UserPromptMessage(content=text)],
                                    model_parameters={"temperature": 0}, tools=None, stop=None, stream=False)
            content = result.message.content if isinstance(result.message.content, str) else str(result.message.content)
            verdicts = parse_judge(content)
            row.update({"answer": content[:300], "entailed": None if verdicts is None else verdicts.get(1)})
        except Exception as exc:  # a failed call is reported for this pair; the others still run
            row["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        out.append(row)
json.dump(out, open(os.environ["LEGAL_JUDGE_OUT"], "w", encoding="utf-8"), ensure_ascii=False)
"""


def run_in_pilot(job: dict) -> list[dict]:
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder) / "in.json", Path(folder) / "out.json"
        source.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        env = {**os.environ, "LEGAL_JUDGE_IN": str(source), "LEGAL_JUDGE_OUT": str(target)}
        done = subprocess.run([str(PILOT), "manage", "shell", "-c", PROGRAM], env=env, capture_output=True, text=True, check=False)
        if done.returncode != 0 or not target.exists():
            sys.stderr.write(done.stdout[-2000:] + done.stderr[-4000:])
            raise SystemExit("the pilot backend did not finish the run")
        return json.loads(target.read_text(encoding="utf-8"))


def score(pairs: list[dict], rows: list[dict], repeat: int) -> dict:
    expected = {p["id"]: p for p in pairs}
    rounds = []
    for n in range(1, repeat + 1):
        mine = [r for r in rows if r["round"] == n]
        wrong = [r for r in mine if expected[r["id"]]["expected"] == "not_entailed"]
        right = [r for r in mine if expected[r["id"]]["expected"] == "entailed"]
        caught = [r for r in wrong if "error" not in r and r["entailed"] is not True]
        rejected = [r for r in right if "error" not in r and r["entailed"] is not True]
        missed = Counter(expected[r["id"]]["error"] for r in wrong if "error" not in r and r["entailed"] is True)
        rounds.append(
            {
                "round": n,
                "caught_wrong": f"{len(caught)}/{len(wrong)}",
                "caught_rate": round(len(caught) / len(wrong), 3) if wrong else None,
                "rejected_right": f"{len(rejected)}/{len(right)}",
                "rejected_rate": round(len(rejected) / len(right), 3) if right else None,
                "unreadable": sum(1 for r in mine if "error" not in r and r["entailed"] is None),
                "errors": sum(1 for r in mine if "error" in r),
                "missed_by_kind": dict(missed),
            }
        )
    by_pair: dict[str, set] = {}
    for r in rows:
        if "error" not in r:
            by_pair.setdefault(r["id"], set()).add(r["entailed"])
    unstable = sorted(i for i, seen in by_pair.items() if len(seen) > 1)
    passed = all(
        r["errors"] == 0 and r["caught_rate"] is not None and r["caught_rate"] >= CATCH_MIN and r["rejected_rate"] <= REJECT_MAX
        for r in rounds
    )
    return {"rounds": rounds, "unstable_pairs": unstable, "enable_judge": passed}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--set", required=True)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--provider", default="langgenius/openrouter/openrouter")
    parser.add_argument("--model", default="google/gemma-4-31b-it")
    parser.add_argument("--limit", type=int, default=0, help="only the first N pairs (a trial call)")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    pairs = [json.loads(line) for line in Path(args.set).read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.limit:
        pairs = pairs[: args.limit]
    job = {"dataset": TEST_KB, "provider": args.provider, "model": args.model, "repeat": args.repeat, "prompt": JUDGE_PROMPT, "pairs": pairs}
    rows = run_in_pilot(job)
    result = {"model": args.model, "provider": args.provider, "repeat": args.repeat, "pairs": len(pairs), **score(pairs, rows, args.repeat)}
    result["calls"] = rows
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    summary = {k: v for k, v in result.items() if k != "calls"}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if result["enable_judge"] else 1


if __name__ == "__main__":
    sys.exit(main())
