"""Grade the legal test app on the gold set: deterministic, no model, no substring matching.

    cd HCC-BE && unset VIRTUAL_ENV     (HCC-BE's environment has openpyxl, for the sealed workbook and the review files)
    uv run --quiet python ../HCC/scripts/run-legal-eval.py --gold ../HCC/eval/gold-legal/gold-open-approved.json [--repeat 3]
    uv run --quiet python ../HCC/scripts/run-legal-eval.py --sealed "<sealed workbook>" --out "<folder outside the project>" --acceptance

Each turn is sent with its ask date and the knowledge base revision (the waiting one, or the live one in acceptance
mode); its answer is graded from the trace (GET /v1/legal/traces/<message_id>):

- behaviour: the outcome the expected behaviour takes ("answer" takes answered or quote_only); refusing a question the
  knowledge base answers is a wrong refusal;
- nodes: every required node cited (in a not-in-force answer, cited or named in an effect note on its node), every
  cited node in the turn's allowed set computed by gold-precheck.py (a
  near-duplicate of a required node is a wrong subject, another node a wrong source), a merged wording with its amending
  statements;
- facts: each required (value, unit[, whom]) in facts_shown, or in the pairs read from the claim and quote parts; no
  forbidden one in facts_shown or in the claims; every number of a claim backed by the facts or quotations shown with it;
  the pairs of the facts lines equal to facts_shown; numbers in quotations, the restated question and notes are not claims;
- notes: each required note kind present; every answer carries the fixed note;
- date: as_of and its kind, and that date written in the as_of line.

A question passes when every turn of every run (3 by default) passes. An answer that passes is then compared with the
answers the legal reviewer approved (approved-answers.jsonl): a question never read yet passes and is listed for its
first reading (first-read.xlsx); other words than an approved answer wait in review-queue.xlsx, and in acceptance mode
the command fails while that queue is not empty. Exit 0 only when every question passes; 2 when the run cannot be graded
(no current computed file, a provisional knowledge base in acceptance mode, --out inside the project).

The sealed run asks as the user legal-sealed and prints only counts per group, the ids that failed and the error types;
the details go to --out, outside the project. The open run asks as legal-eval.
"""

import argparse
import csv
import hashlib
import importlib.util
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gold_common as common  # noqa: E402

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
WORKSPACE = PROJECT.parent
GOLD = PROJECT / "eval" / "gold-legal"
STATE = PROJECT / "chatflow-legal" / "state.json"
CATEGORIES = {
    "wrong_content": "sai nội dung",
    "wrong_source": "sai nguồn",
    "incomplete": "thiếu ý",
    "wrong_date": "sai ngày áp dụng",
    "wrong_subject": "sai đối tượng",
    "wrong_refusal": "từ chối sai",
    "wrong_behaviour": "sai hành vi",
}
EXPECTED_OUTCOMES = {
    "answer": ("answered", "quote_only"),
    "answer_conditional": ("answered_with_conditions",),
    "ask_subject": ("asked_back",),
    "refuse": ("refused",),
    "not_in_force": ("not_in_force",),
}
ANSWERED = ("answered", "answered_with_conditions", "quote_only")
DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
AMENDED_LABEL = "được sửa đổi bởi"


def problem(category: str, detail: str = "") -> dict:
    return {"category": category, "detail": detail}


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- grading one turn ----------------------------------------------------------------------------------------------------


def _number(value) -> int | float:
    return common._value(Decimal(str(value)))


def _shown(facts_shown: list[dict]) -> list[tuple[tuple, str, str, str]]:
    """(values, unit, whom, node) of each fact the trace records as shown. A fact open at its lower end ("dưới 12
    tuổi": low null) is its upper end alone, as its line prints it."""
    out = []
    for f in facts_shown or []:
        if f.get("low") is None and f.get("high") is None:
            continue
        high = _number(f["high"] if f.get("high") is not None else f["low"])
        low = high if f.get("low") is None else _number(f["low"])
        out.append(
            (
                (low,) if low == high else (low, high),
                (f.get("unit") or "").lower(),
                (f.get("applies_to") or "").lower(),
                f.get("node_key") or "",
            )
        )
    return out


def _pairs(parts: list[dict]) -> set[tuple[tuple, str]]:
    return {pair for p in parts for pair in common.pairs(p.get("text") or "")}


def _dates(parts: list[dict]) -> set[str]:
    return {f"{y}-{int(m):02}-{int(d):02}" for p in parts for d, m, y in DATE.findall(p.get("text") or "")}


def behaviour_problems(turn: dict, trace: dict) -> list[dict]:
    expected, outcome = turn.get("expected"), trace.get("outcome")
    if outcome in EXPECTED_OUTCOMES.get(expected, ()):
        return []
    if outcome == "refused" and expected != "refuse":
        return [problem("wrong_refusal", f"{outcome}, mong đợi {expected}")]
    return [problem("wrong_behaviour", f"{outcome}, mong đợi {expected}")]


def _claim_backing(parts: list[dict], shown: list[tuple]) -> list[dict]:
    """Every number a claim states is shown with it: in the facts recorded for the nodes shown after it (up to the next
    claim) or for its own node, or in a quotation shown with it."""
    out = []
    claims = [i for i, p in enumerate(parts) if p["kind"] == "claim"]
    for index, at in enumerate(claims):
        claim = parts[at]
        following = parts[at + 1 : claims[index + 1] if index + 1 < len(claims) else len(parts)]
        nodes = {p.get("node_key") for p in following if p.get("node_key")} | {claim.get("node_key")}
        backing = {(v, u) for v, u, _w, node in shown if node in nodes}
        backing |= _pairs([p for p in following if p["kind"] == "quote"])
        backing |= _pairs([p for p in parts if p["kind"] == "quote" and p.get("node_key") == claim.get("node_key")])
        for pair in common.pairs(claim.get("text") or ""):
            if pair not in backing:
                out.append(problem("wrong_content", f"con số trong ý không có trong dữ kiện hay câu trích đi kèm: {pair}"))
    return out


def grade_turn(turn: dict, trace: dict | None, computed_turn: dict) -> list[dict]:
    """The problems of one answer against one turn of the gold set ([] when it passes)."""
    if not trace:
        return [problem("wrong_behaviour", "không có bản lưu vết")]
    out = behaviour_problems(turn, trace)
    expected, outcome = turn.get("expected"), trace.get("outcome")
    cited = [c.get("node_key") for c in trace.get("cited") or []]
    parts = trace.get("answer_parts") or []
    if expected in ("refuse", "ask_subject"):
        if cited:
            out.append(problem("wrong_behaviour", f"{expected} mà vẫn có mã nút: {', '.join(cited)}"))
        if expected == "ask_subject":
            options = {common.norm(o) for o in trace.get("options") or []}
            missing = [o for o in turn.get("options") or [] if common.norm(o) not in options]
            if missing:
                out.append(problem("wrong_behaviour", f"thiếu lựa chọn: {'; '.join(missing)}"))
        return out
    if outcome not in (*ANSWERED, "not_in_force"):
        return out
    allowed, near = set(computed_turn.get("allowed_computed") or []), set(computed_turn.get("near_duplicates") or [])
    # a not-in-force answer names the provision asked about in an effect note on its node, never quoting or citing it
    named = {p.get("node_key") for p in parts if p["kind"] == "effect_note"} if outcome == "not_in_force" else set()
    out += [problem("incomplete", f"thiếu nút bắt buộc {k}") for k in turn.get("required_nodes") or [] if k not in cited and k not in named]
    for key in cited:
        if key not in allowed:
            out.append(problem("wrong_subject" if key in near else "wrong_source", key))
    for node, statements in (computed_turn.get("phrase_edits") or {}).items():
        merged = any(p["kind"] == "label" and p.get("node_key") == node and AMENDED_LABEL in (p.get("text") or "") for p in parts)
        if merged and not all(s in cited for s in statements):
            out.append(
                problem("wrong_source", f"câu đã ghép {node} thiếu mục sửa đổi {', '.join(s for s in statements if s not in cited)}")
            )
    shown = _shown(trace.get("facts_shown"))
    shown_pairs = {(v, u) for v, u, _w, _n in shown}
    shown_whom = {(v, u, w) for v, u, w, _n in shown}
    claims = _pairs([p for p in parts if p["kind"] == "claim"])
    quotes = _pairs([p for p in parts if p["kind"] == "quote"])
    for raw in turn.get("required_facts") or []:
        values, unit, whom = common.fact(raw)
        found = (values, unit, whom) in shown_whom if whom else (values, unit) in shown_pairs | claims | quotes
        if not found:
            out.append(problem("incomplete", f"thiếu ý: {raw}"))
    for raw in turn.get("forbidden_facts") or []:
        values, unit, whom = common.fact(raw)
        hit = (values, unit, whom) in shown_whom if whom else (values, unit) in shown_pairs | claims
        if hit:
            out.append(problem("wrong_content", f"có ý cấm: {raw}"))
    out += _claim_backing(parts, shown)
    lines = _pairs([p for p in parts if p["kind"] == "facts"])
    if lines != shown_pairs:
        out.append(
            problem(
                "wrong_content",
                f"dòng dữ kiện và facts_shown lệch nhau: thừa {sorted(lines - shown_pairs)}, thiếu {sorted(shown_pairs - lines)}",
            )
        )
    for kind in turn.get("required_notes") or []:
        if not any(p["kind"] == "note" and p.get("note_kind") == kind for p in parts):
            out.append(problem("incomplete", f"thiếu ghi chú {kind}"))
    if outcome in ANSWERED and not any(p["kind"] == "fixed_note" for p in parts):
        out.append(problem("incomplete", "thiếu dòng cố định về thẩm quyền áp dụng"))
    if trace.get("as_of") != turn.get("as_of") or trace.get("as_of_kind") != turn.get("as_of_kind"):
        out.append(
            problem(
                "wrong_date", f"{trace.get('as_of')} ({trace.get('as_of_kind')}), mong đợi {turn.get('as_of')} ({turn.get('as_of_kind')})"
            )
        )
    elif turn.get("as_of") not in _dates([p for p in parts if p["kind"] == "as_of"]):
        out.append(problem("wrong_date", "câu trả lời không ghi mốc ngày đã dùng"))
    return out


# --- a question, a run, the summary --------------------------------------------------------------------------------------------


def grade_question(row: dict, runs: list[list[dict]], computed_turns: dict) -> dict:
    """A question passes when every turn of every run passes; runs[i][j] is {"answer", "trace"} of turn j in run i."""
    graded_runs = []
    for run in runs:
        turns = []
        for n, turn in enumerate(row["turns"], 1):
            got = run[n - 1] if n - 1 < len(run) else None
            problems = grade_turn(turn, got.get("trace") if got else None, computed_turns.get(f"{row['id']}#{n}") or {})
            if got is None:
                problems = [problem("wrong_behaviour", "không có câu trả lời")]
            turns.append(
                {
                    "turn": n,
                    "question": turn.get("question", ""),
                    "answer": (got or {}).get("answer", ""),
                    "outcome": ((got or {}).get("trace") or {}).get("outcome"),
                    "problems": problems,
                    "passed": not problems,
                }
            )
        graded_runs.append({"passed": all(t["passed"] for t in turns), "turns": turns})
    return {
        "id": row["id"],
        "group": row.get("group", ""),
        "passed": bool(graded_runs) and all(r["passed"] for r in graded_runs),
        "runs": graded_runs,
    }


def summarize(results: list[dict]) -> dict:
    by_group: dict[str, dict] = defaultdict(lambda: {"questions": 0, "passed": 0})
    by_category = dict.fromkeys(CATEGORIES, 0)
    failed = {}
    for result in results:
        by_group[result["group"]]["questions"] += 1
        by_group[result["group"]]["passed"] += int(result["passed"])
        kinds = sorted({p["category"] for run in result["runs"] for t in run["turns"] for p in t["problems"]})
        for kind in kinds:
            by_category[kind] += 1
        if not result["passed"]:
            failed[result["id"]] = kinds
    return {
        "questions": len(results),
        "passed": sum(r["passed"] for r in results),
        "failed": failed,
        "by_group": dict(by_group),
        "by_category": by_category,
    }


def exit_code(summary: dict, *, queue: list, acceptance: bool) -> int:
    return 1 if summary["failed"] or (acceptance and queue) else 0


def stamp(state: dict, gold_path: Path, rows: list[dict], traces: list[dict]) -> dict:
    first = next((t for t in traces if t), {})
    return {
        "app_id": state.get("app_id"),
        "prompt_hash": state.get("prompt_hash"),
        "with_judge": state.get("with_judge"),
        "model": first.get("model"),
        "provider": first.get("provider"),
        "kb_revision": first.get("kb_revision"),
        "synonym_version": first.get("synonym_version"),
        "provisional": first.get("provisional"),
        "questions_file": gold_path.name,
        "questions_sha256": common.sha256_file(gold_path),
        "ask_dates": {r["id"]: [t.get("ask_date") for t in r["turns"]] for r in rows},
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "grader_sha256": common.sha256_file(Path(__file__)),
    }


# --- the approved answers ------------------------------------------------------------------------------------------------------


def _sha(text: str) -> str:
    return hashlib.sha256((text or "").encode()).hexdigest()


class Store:
    """The answers the legal reviewer approved: question, turn, hash and words of the answer, reviewer, date."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.rows = (
            [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()] if self.path.exists() else []
        )

    def approved(self, qid: str, turn: int) -> list[dict]:
        return [r for r in self.rows if r["id"] == qid and r["turn"] == turn]

    def add(self, qid: str, turn: int, answer: str, reviewer: str, day: str) -> None:
        if not any(r["sha256"] == _sha(answer) for r in self.approved(qid, turn)):
            self.rows.append({"id": qid, "turn": turn, "sha256": _sha(answer), "answer": answer, "reviewer": reviewer, "reviewed_on": day})

    def save(self) -> None:
        self.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in self.rows), encoding="utf-8")


def review(results: list[dict], store: Store) -> tuple[list[dict], list[dict]]:
    """The answers that passed the grader and were never read (first reading), and those in other words than every
    approved answer of their question (review queue)."""
    first, queue, seen = [], [], set()
    for result in results:
        if not result["passed"]:
            continue
        for run in result["runs"]:
            for t in run["turns"]:
                key = (result["id"], t["turn"], _sha(t["answer"]))
                if key in seen:
                    continue
                seen.add(key)
                approved = store.approved(result["id"], t["turn"])
                item = {"id": result["id"], "turn": t["turn"], "question": t["question"], "answer": t["answer"], "sha256": key[2]}
                if not approved:
                    first.append(item)
                elif key[2] not in {a["sha256"] for a in approved}:
                    queue.append({**item, "approved": approved[-1]["answer"]})
    return first, queue


FIRST_COLUMNS = ["Mã câu", "Lượt", "Câu hỏi", "Câu trả lời", "Đúng/Sai", "Ghi chú", "Mã băm"]
QUEUE_COLUMNS = ["Mã câu", "Lượt", "Câu hỏi", "Câu trả lời mới", "Bản đã duyệt gần nhất", "Đúng/Sai", "Ghi chú", "Mã băm"]


def _write_table(path: Path, columns: list[str], rows: list[list]) -> Path:
    try:
        import openpyxl
    except ImportError:
        path = path.with_suffix(".csv")
        with open(path, "w", encoding="utf-8-sig", newline="") as handle:
            csv.writer(handle).writerows([columns, *rows])
        return path
    book = openpyxl.Workbook()
    book.active.append(columns)
    for row in rows:
        book.active.append(row)
    book.save(path)
    return path


def write_review_files(first: list[dict], queue: list[dict], folder: Path) -> list[Path]:
    out = []
    if first:
        rows = [[i["id"], i["turn"], i["question"], i["answer"], "", "", i["sha256"]] for i in first]
        out.append(_write_table(Path(folder) / "first-read.xlsx", FIRST_COLUMNS, rows))
    if queue:
        rows = [[i["id"], i["turn"], i["question"], i["answer"], i["approved"], "", "", i["sha256"]] for i in queue]
        out.append(_write_table(Path(folder) / "review-queue.xlsx", QUEUE_COLUMNS, rows))
    return out


def _read_table(path: Path) -> list[dict]:
    if path.suffix == ".csv":
        with open(path, encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))
    import openpyxl

    grid = list(openpyxl.load_workbook(path, read_only=True).active.iter_rows(values_only=True))
    return [dict(zip([str(c) for c in grid[0]], values, strict=False)) for values in grid[1:]]


def accept_queue(path: Path, store_path: Path, reviewer: str, day: str) -> int:
    """Add the answers marked Đúng in a first-reading or review-queue file to the approved answers."""
    store = Store(store_path)
    added = 0
    for row in _read_table(Path(path)):
        if common.norm(str(row.get("Đúng/Sai") or "")).lower() == "đúng":
            answer = row.get("Câu trả lời mới", row.get("Câu trả lời")) or ""
            store.add(str(row["Mã câu"]), int(row["Lượt"]), str(answer), reviewer, day)
            added += 1
    store.save()
    return added


# --- running ---------------------------------------------------------------------------------------------------------------------


class Stop(Exception):
    """The run cannot be graded."""


def read_gold(path: Path) -> list[dict]:
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return json.loads(path.read_text(encoding="utf-8"))["questions"]


def make_client(state_path: Path, user: str):
    client = _load("legal_eval_client", "legal_eval_client.py")
    state = json.loads(state_path.read_text(encoding="utf-8"))
    return client.Client(state.get("base") or "http://localhost:8000", client.load_key(state, state_path), user=user)


def ask(client, rows: list[dict], revision: str, computed: dict, acceptance: bool) -> list[list[dict]]:
    """One run: every turn of every question, in its own conversation."""
    runs = []
    for row in rows:
        conversation, turns = "", []
        for turn in row["turns"]:
            got = client.turn(turn["question"], {"ask_date": turn.get("ask_date") or "", "kb_revision": revision}, conversation)
            conversation = got.get("conversation_id") or conversation
            trace = got.get("trace")
            if trace:
                problem_text = common.computed_problem(
                    computed, computed.get("gold_sha256", computed.get("sealed_sha256")), trace.get("kb_revision")
                )
                if problem_text:
                    raise Stop(problem_text)
                if acceptance and trace.get("provisional"):
                    raise Stop("kho thử đang dùng bản đăng tạm (provisional): chế độ nghiệm thu chỉ chạy trên phiên bản đã duyệt")
            turns.append({"answer": got.get("answer", ""), "trace": trace, "seconds": got.get("seconds"), "status": got.get("status")})
            if got.get("status") != 200:
                break
        runs.append(turns)
    return runs


def main(argv: list[str] | None = None, client_factory=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--gold", type=Path)
    source.add_argument("--sealed", type=Path)
    parser.add_argument("--computed", type=Path)
    parser.add_argument("--trees", type=Path, default=GOLD)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--only", default="", help="question ids, comma separated")
    parser.add_argument("--acceptance", action="store_true")
    parser.add_argument("--revision", help="kb_revision input: candidate (default) or live (default in acceptance mode)")
    parser.add_argument("--state", type=Path, default=STATE)
    args = parser.parse_args(argv)
    sealed = args.sealed is not None
    source_path = args.sealed if sealed else args.gold
    out = (args.out or (source_path.parent if sealed else GOLD)).resolve()
    if sealed and (out == WORKSPACE.resolve() or WORKSPACE.resolve() in out.parents):
        print("từ chối: kết quả của phần niêm phong phải nằm ngoài thư mục dự án (--out)")
        return 2
    out.mkdir(parents=True, exist_ok=True)
    if sealed:
        precheck = _load("gold_precheck", "gold-precheck.py")
        rows, _where, _problems, _shares = precheck.load_sealed(source_path, precheck.Trees.load(args.trees))
    else:
        rows = read_gold(source_path)
    name = f"{source_path.stem}.computed.json"
    if not sealed and source_path.name.startswith("gold-open"):
        name = "gold-open-computed.json"
    computed_path = args.computed or source_path.with_name(name)
    computed = json.loads(computed_path.read_text(encoding="utf-8")) if computed_path.exists() else {}
    stale = common.computed_problem(computed, common.sha256_file(source_path), computed.get("kb_revision"))
    if stale:
        print(f"dừng: {stale}")
        return 2
    turns = computed["turns"]
    if sealed:
        for row in rows:
            for n, turn in enumerate(row["turns"], 1):
                turn["required_nodes"] = turns.get(f"{row['id']}#{n}", {}).get("required_nodes", turn["required_nodes"])
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    rows = [r for r in rows if not only or r["id"] in only]
    user = "legal-sealed" if sealed else "legal-eval"
    client = client_factory(user) if client_factory else make_client(args.state, user)
    revision = args.revision or ("live" if args.acceptance else "candidate")
    try:
        rounds = [ask(client, rows, revision, computed, args.acceptance) for _ in range(args.repeat)]
    except Stop as stop:
        print(f"dừng: {stop}")
        return 2
    results = [grade_question(row, [rounds[r][i] for r in range(len(rounds))], turns) for i, row in enumerate(rows)]
    summary = summarize(results)
    store = Store(args.store or out / "approved-answers.jsonl")
    first, queue = review(results, store)
    files = write_review_files(first, queue, out)
    state = json.loads(args.state.read_text(encoding="utf-8")) if args.state.exists() else {}
    traces = [t["trace"] for run in rounds for turns_ in run for t in turns_ if t.get("trace")]
    run_stamp = stamp(state, source_path, rows, traces)
    when = datetime.now().strftime("%y%m%d-%H%M%S")
    report = {
        "stamp": run_stamp,
        "summary": summary,
        "pending_review": sorted({i["id"] for i in queue}),
        "first_read": sorted({i["id"] for i in first}),
        "results": results,
    }
    (out / f"results-{when}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    code = exit_code(summary, queue=queue, acceptance=args.acceptance)
    for group, counts in sorted(summary["by_group"].items()):
        print(f"{counts['passed']}/{counts['questions']}  {group}")
    for kind, count in summary["by_category"].items():
        if count:
            print(f"{kind} ({CATEGORIES[kind]}): {count}")
    for qid, kinds in sorted(summary["failed"].items()):
        print(f"{qid}: {', '.join(kinds)}")
    if queue:
        print(f"chờ duyệt lại: {', '.join(sorted({i['id'] for i in queue}))}")
    print(
        f"{summary['passed']}/{summary['questions']} câu đạt qua {args.repeat} lượt chạy; kết quả chi tiết: {out}"
        + (f"; {len(files)} file chờ người đọc" if files else "")
    )
    if code == 0 and args.acceptance:
        last = {**run_stamp, "questions": summary["questions"]}
        (out / "last-pass.json").write_text(json.dumps(last, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
