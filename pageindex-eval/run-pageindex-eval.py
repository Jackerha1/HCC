"""Index the HCC documents with PageIndex (local mode) and ask it HCC's question set.

PageIndex runs on the same model as HCC (google/gemma-4-31b-it through OpenRouter) for both indexing
and chat. The answers are graded by grade() from ../scripts/run-chatbot-eval.py, so the score means
the same as HCC's results in ../eval/. The OpenRouter key is read from rag-local/env.json and is never
printed. Documents stay on this machine except for the page text the model reads through OpenRouter.

usage: py312/bin/python -I run-pageindex-eval.py index [--only KEY,KEY]
       py312/bin/python -I run-pageindex-eval.py ask --questions ../eval/questions-30.json --out OUT.json
                                                     [--only 3,17] [--route]

--route is a diagnostic, not how HCC is used: each question is limited to the documents its "doc" field
names (all documents for an out-of-scope question), so finding the right document is taken out of the test.
"""

import argparse
import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD_APP = HERE.parents[2]
sys.path.insert(0, str(BUILD_APP / "HCC" / "PageIndex"))

MODEL = "google/gemma-4-31b-it"  # HCC's published model (OpenRouter id)
LITELLM_MODEL = f"openrouter/{MODEL}"
STORE = HERE / "store"
DOC_IDS = STORE / "doc-ids.json"
PRICE_IN, PRICE_OUT = 0.20, 0.40  # USD per million tokens on OpenRouter, 2026-12-13

# HCC's basic chat app system prompt (scripts/build-chatflow-draft.py); only the lines that point at
# Dify's context block now point at the documents the tools return.
SYSTEM = """Bạn là "Trợ lý Hành chính công", hỗ trợ người dân và cán bộ tra cứu quy định về giấy phép lái xe, đào tạo và sát hạch lái xe, đăng ký xe, biển số xe và trật tự an toàn giao thông đường bộ.

NGUYÊN TẮC BẮT BUỘC:
1. Chỉ trả lời dựa trên nội dung các văn bản tra cứu được bằng công cụ. Không dùng kiến thức bên ngoài, không suy đoán, không bịa số liệu, thời hạn hay lệ phí.
2. Mỗi ý quan trọng phải ghi nguồn cụ thể ở cuối câu, dạng: (Điều X, khoản Y – <số hiệu văn bản>). Số hiệu văn bản lấy từ dòng trong ngoặc vuông [...] ở đầu mỗi trang văn bản. Với Quy chuẩn QCVN 15:2026/BCA thì ghi số mục, ví dụ (mục 2.1.5 – QCVN 15:2026/BCA).
3. Nếu văn bản không có thông tin để trả lời, nói rõ: "Các văn bản hiện có chưa quy định cụ thể nội dung này." và khuyên người hỏi liên hệ cơ quan có thẩm quyền hoặc Cổng Dịch vụ công quốc gia. Không trả lời lan man.
4. Thông tư 17/2026/TT-BXD sửa đổi, bổ sung Thông tư 14/2025/TT-BXD: khi hai văn bản cùng quy định một nội dung, áp dụng nội dung của Thông tư 17/2026/TT-BXD. Nghị định 160/2024/NĐ-CP đã bị Nghị định 94/2026/NĐ-CP bãi bỏ từ ngày 01/07/2026, không áp dụng nữa.
5. Câu hỏi về thủ tục: trình bày lần lượt (nếu văn bản có) đối tượng/điều kiện, hồ sơ cần chuẩn bị, nơi nộp, trình tự thực hiện, thời hạn giải quyết, kết quả.
6. Trả lời bằng tiếng Việt, ngắn gọn, dễ hiểu với người dân; dùng gạch đầu dòng khi liệt kê.
7. Không yêu cầu người hỏi cung cấp thông tin cá nhân (số căn cước, số điện thoại, địa chỉ...)."""


def load_grader():
    spec = importlib.util.spec_from_file_location("hcc_eval", HERE.parent / "scripts" / "run-chatbot-eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.grade


def client():
    env = json.loads((BUILD_APP / "rag-local" / "env.json").read_text())
    if env.get("model") != MODEL:
        sys.exit(f"rag-local/env.json names another model; expected {MODEL}")
    os.environ["OPENROUTER_API_KEY"] = env["key"]
    from pageindex import PageIndexClient
    return PageIndexClient(
        index={"model": LITELLM_MODEL, "storage_path": str(STORE), "summary_concurrency": 16},
        chat=LITELLM_MODEL,
    )


def index(args):
    pi = client()
    manifest = json.loads((HERE / "docs" / "manifest.json").read_text())
    ids = json.loads(DOC_IDS.read_text()) if DOC_IDS.exists() else {}
    only = set(args.only.split(",")) if args.only else None
    for doc in manifest:
        key = doc["key"]
        if key in ids or (only and key not in only):
            continue
        started = time.time()
        result = pi.submit_document(doc["pdf"])
        ids[key] = result["doc_id"]
        DOC_IDS.write_text(json.dumps(ids, indent=1))
        tree = pi.get_document_structure(result["doc_id"])
        print(f"{key}: {time.time() - started:.0f} s, {count_nodes(tree)} nodes, "
              f"usage {json.dumps(result.get('usage') or {})}", flush=True)


def count_nodes(tree):
    nodes = tree.get("structure", tree) if isinstance(tree, dict) else tree
    return sum(1 + count_nodes(n.get("nodes", [])) for n in nodes or [])


def tool_reads(messages):
    """The tool calls of one run, as 'name(args)' strings, in order."""
    calls = []
    for m in messages or []:
        for call in m.get("tool_calls") or []:
            fn = call.get("function", {})
            calls.append(f"{fn.get('name')}({fn.get('arguments')})")
    return calls


def routed_ids(doc_field, ids):
    """Document ids named by a question's "doc" field ("Thông tư 14/2025/TT-BXD sđ bởi ..."), or None."""
    keys = {f"{n}_{y}" for n, y in re.findall(r"(\d+)/(\d{4})", doc_field)}
    picked = [doc_id for key, doc_id in ids.items() if key.split("_TT")[0].split("_ND")[0].split("_QH")[0] in keys]
    return picked or None


def ask(args):
    pi = client()
    ids = json.loads(DOC_IDS.read_text())
    grade = load_grader()
    questions = json.loads(Path(args.questions).read_text())["questions"]
    only = {int(x) for x in args.only.split(",")} if args.only else None
    results, tokens = [], {"prompt": 0, "completion": 0}
    for q in questions:
        if only and q["id"] not in only:
            continue
        history, turns = [{"role": "system", "content": SYSTEM}], []
        for turn in q["turns"]:
            history.append({"role": "user", "content": turn["q"]})
            started = time.time()
            try:
                target = routed_ids(q["doc"], ids) if args.route else None
                resp = pi.chat(history, doc_id=target, protocol="chat_completions")
                answer = resp["choices"][0]["message"]["content"] or ""
                usage, calls = resp.get("usage") or {}, tool_reads(resp.get("messages"))
            except Exception as exc:  # a failed run is graded as a wrong answer, not retried silently
                answer, usage, calls = f"[LỖI] {type(exc).__name__}: {exc}", {}, []
            seconds = round(time.time() - started, 1)
            history.append({"role": "assistant", "content": answer})
            tokens["prompt"] += usage.get("prompt_tokens", 0)
            tokens["completion"] += usage.get("completion_tokens", 0)
            missing, wrong = grade(turn, answer)
            ok = not missing and not wrong
            turns.append({"q": turn["q"], "answer": answer, "ok": ok, "missing": missing, "wrong": wrong,
                          "seconds": seconds, "tool_calls": calls, "usage": usage})
        ok = all(t["ok"] for t in turns)
        results.append({"id": q["id"], "ok": ok, "turns": turns})
        print(f"Q{q['id']:>2} {'PASS' if ok else 'FAIL'} {sum(t['seconds'] for t in turns):5.1f}s "
              f"{len(turns[-1]['tool_calls'])} tools  missing={turns[-1]['missing']} wrong={turns[-1]['wrong']}",
              flush=True)
    cost = (tokens["prompt"] * PRICE_IN + tokens["completion"] * PRICE_OUT) / 1e6
    out = {"engine": "PageIndex 0.8.11 local (flash index)" + (", routed to the expected documents" if args.route else ""),
           "model": MODEL,
           "passed": sum(r["ok"] for r in results), "total": len(results),
           "tokens": tokens, "cost_usd": round(cost, 4), "results": results}
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"{out['passed']}/{out['total']} passed, {tokens} tokens, ~${cost:.3f}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("index")
    p.add_argument("--only")
    p = sub.add_parser("ask")
    p.add_argument("--questions", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--only")
    p.add_argument("--route", action="store_true")
    args = ap.parse_args()
    {"index": index, "ask": ask}[args.cmd](args)


if __name__ == "__main__":
    main()
