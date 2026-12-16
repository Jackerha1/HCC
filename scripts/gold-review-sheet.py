"""Files of the gold question set for the legal reviewer.

    cd HCC-BE && unset VIRTUAL_ENV       (HCC-BE's environment has openpyxl)
    uv run --quiet python ../HCC/scripts/gold-review-sheet.py sealed-template [--out PATH]
    uv run --quiet python ../HCC/scripts/gold-review-sheet.py export ../HCC/eval/gold-legal/gold-open-draft.jsonl [--cross 30]
    uv run --quiet python ../HCC/scripts/gold-review-sheet.py import REVIEWED.xlsx --draft ../HCC/eval/gold-legal/gold-open-draft.jsonl \\
        --reviewer "Tên người duyệt" [--cross-reviewer "Tên"] [--date 2026-12-20] [--into gold-open-approved.json]

sealed-template: the empty workbook in which the legal reviewer writes the sealed part of the gold set (about 100
questions) from the official texts, outside the project folders: one row per turn of a question, and a second sheet
with the share of each group and the cross-cutting quotas. The questions written in it are never read by the people
or the AI building the answering chatflow before the acceptance run.

export: the open part for the legal reviewer, one row per turn (sheet "Câu hỏi", sorted by group and article), with the
legal rulings, the rules for choosing the date applied and the scope of the knowledge base on three more sheets, and the
first sheet again as CSV (UTF-8 with BOM). About 30 questions spread over the groups are marked for a second reviewer.

import: every row must say Đúng, Sai or Sửa. A Sửa row is read back from its cells (question, date, answer, quotations,
sources, facts) and checked again; a Sai question is left out and needs a reviewed replacement; a second review that
disagrees needs the final word in "Ghi chú duyệt chéo". The result, gold-open-approved.json, carries the reviewers, the
date and the source hashes of each act, and the text of every node it refers to is kept in tree-at-approval.json.
Nothing is written while a row is undecided or a corrected row fails the machine check.
"""

import argparse
import csv
import importlib.util
import json
import re
import sys
from datetime import date
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gold_common as common  # noqa: E402

_spec = importlib.util.spec_from_file_location("gold_precheck", Path(__file__).resolve().parent / "gold-precheck.py")
precheck = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(precheck)

HERE = Path(__file__).resolve().parent.parent
GOLD = HERE / "eval" / "gold-legal"
DEFAULT_OUT = GOLD / "sealed-template.xlsx"
RULINGS = HERE / "legal-sources" / "legal-rulings.md"
HEAD = PatternFill("solid", fgColor="DDEBF7")
CROSS_FILL = PatternFill("solid", fgColor="FFF2CC")

COLUMNS = [
    ("Mã câu", 10, "N-001, N-002, …; các lượt của một câu hội thoại dùng chung mã câu"),
    ("Nhóm", 28, "một nhóm ở trang 'Phân bổ'"),
    ("Lượt", 6, "1, 2, 3… (câu một lượt ghi 1)"),
    ("Câu hỏi", 50, "viết như người dân hỏi"),
    ("Nói thường ngày", 10, "ghi 'có' khi câu dùng cách nói thường ngày, viết tắt, không dấu (để đếm hạn mức 25%)"),
    ("Ngày hỏi", 12, "ngày giả lập của lượt hỏi, dạng 2026-12-20"),
    ("Hành vi mong đợi", 22, "chọn trong danh sách"),
    ("Mốc ngày áp dụng", 14, "ngày mà câu trả lời phải dùng để xét hiệu lực"),
    ("Loại mốc", 18, "chọn trong danh sách"),
    ("Nguồn bắt buộc", 40, "địa chỉ pháp lý, mỗi địa chỉ một dòng trong ô"),
    ("Nguồn được phép thêm", 40, "địa chỉ pháp lý được phép trích thêm, mỗi địa chỉ một dòng"),
    ("Ý bắt buộc", 40, "mỗi ý một dòng: giá trị, đơn vị, áp cho ai (cá nhân / tổ chức) khi điều khoản có hai khung"),
    ("Ý cấm", 30, "điều câu trả lời không được nói, mỗi ý một dòng"),
    ("Ghi chú bắt buộc", 22, "ví dụ: nội dung trong hình không được nạp; ghi chú phạm vi"),
    ("Lựa chọn khi hỏi lại", 30, "với câu 'hỏi lại': các lựa chọn mong đợi, mỗi lựa chọn một dòng"),
    ("Đáp án ngắn", 40, "để người chấm đọc"),
    ("Người soạn", 16, ""),
    ("Ngày soạn", 12, ""),
]
GROUPS = common.GROUPS
QUOTAS = common.QUOTAS

REVIEW_SHEET = "Câu hỏi"
SHEETS = [REVIEW_SHEET, "Kết luận pháp lý", "Nguyên tắc chọn mốc ngày", "Phạm vi kho"]
REVIEW_COLUMNS = [
    "Mã câu",
    "Nhóm",
    "Lượt",
    "Câu hỏi",
    "Ngày hỏi",
    "Đáp án",
    "Câu trích nguyên văn",
    "Nguồn",
    "Mốc ngày áp dụng",
    "Hành vi mong đợi",
    "Ý bắt buộc",
    "Ý cấm",
    "Đúng/Sai/Sửa",
    "Ghi chú",
    "Duyệt chéo",
    "Ghi chú duyệt chéo",
]
WIDTHS = [8, 26, 5, 40, 11, 40, 60, 40, 18, 18, 30, 20, 10, 30, 10, 30]
VERDICTS = ("Đúng", "Sai", "Sửa")
CROSS_MARK = "(cần duyệt chéo)"
OPTIONS_HEAD = "Lựa chọn khi hỏi lại:"
NOTE_HEAD = "ghi chú:"
DATE_RULES = [
    "Dùng ngày hỏi khi câu hỏi không nêu ngày nào.",
    "Câu hỏi nêu một ngày thì dùng ngày đó.",
    "Với xử phạt: hành vi đã kết thúc thì xét theo lúc thực hiện hành vi; hành vi đang thực hiện thì xét theo lúc phát hiện.",
    "Câu hỏi chỉ nêu tháng hoặc năm thì xét theo cả kỳ đó; kỳ có mốc hiệu lực ở giữa thì trả lời kèm điều kiện.",
]


def _sheet_head(ws, names, widths):
    ws.append(names)
    for index, width in enumerate(widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(index)].width = width
        ws.cell(1, index).font = Font(bold=True)
        ws.cell(1, index).fill = HEAD
        ws.cell(1, index).alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"


def sealed_share(total: int) -> int:
    return common.sealed_share(total)


def sealed_template(out: Path) -> None:
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = "Câu niêm phong"
    ws.append([name for name, _, _ in COLUMNS])
    ws.append([hint for _, _, hint in COLUMNS])
    for index, (_, width, _) in enumerate(COLUMNS, 1):
        letter = openpyxl.utils.get_column_letter(index)
        ws.column_dimensions[letter].width = width
        ws.cell(1, index).font = Font(bold=True)
        ws.cell(1, index).fill = HEAD
        ws.cell(2, index).font = Font(italic=True, color="808080")
        ws.cell(2, index).alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A3"
    letters = {name: openpyxl.utils.get_column_letter(i) for i, (name, _, _) in enumerate(COLUMNS, 1)}
    for column, values in (
        ("Hành vi mong đợi", list(common.BEHAVIOURS)),
        ("Loại mốc", list(common.DATE_KINDS)),
        ("Nói thường ngày", ["có"]),
    ):
        rule = DataValidation(type="list", formula1='"' + ",".join(values) + '"', allow_blank=True)
        ws.add_data_validation(rule)
        rule.add(f"{letters[column]}3:{letters[column]}600")
    for row in ws.iter_rows(min_row=3, max_row=600, max_col=len(COLUMNS)):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    share = book.create_sheet("Phân bổ")
    share.append(["Nhóm", "Cả bộ câu", "Phần niêm phong (đề xuất)"])
    for cell in share[1]:
        cell.font = Font(bold=True)
        cell.fill = HEAD
    sealed_total = 0
    for name, total in GROUPS:
        if total is None:
            share.append([name])
            share.cell(share.max_row, 1).font = Font(bold=True)
            continue
        part = sealed_share(total)
        sealed_total += part
        share.append([name, total, part])
    share.append(["Tổng", sum(t for _, t in GROUPS if t), sealed_total])
    share.cell(share.max_row, 1).font = Font(bold=True)
    share.append([])
    share.append(["Hạn mức cắt ngang"])
    share.cell(share.max_row, 1).font = Font(bold=True)
    for line in QUOTAS:
        share.append([line])
    share.column_dimensions["A"].width = 110
    share.column_dimensions["B"].width = 12
    share.column_dimensions["C"].width = 26
    out.parent.mkdir(parents=True, exist_ok=True)
    book.save(out)
    print(f"{out}: {len(COLUMNS)} cột, {sum(1 for _, t in GROUPS if t)} nhóm, phần niêm phong đề xuất {sealed_total} câu")


# --- the review sheet ------------------------------------------------------------------------------------------------------


def _source_cell(turn: dict, trees) -> str:
    lines = ["Bắt buộc:", *[f"- {trees.label(k)}" for k in turn.get("required_nodes") or [] if k in trees.nodes]]
    if turn.get("allowed_nodes"):
        lines += ["Được phép thêm:", *[f"- {trees.label(k)}" for k in turn["allowed_nodes"] if k in trees.nodes]]
    return "\n".join(lines) if len(lines) > 1 else ""


def _quote_cell(turn: dict, trees) -> str:
    return "\n\n".join(
        f"{trees.label(q['node']) if q['node'] in trees.nodes else q['node']}: «{q['text']}»" for q in turn.get("quotes") or []
    )


def _answer_cell(turn: dict) -> str:
    text = turn.get("answer") or ""
    if turn.get("options"):
        text += ("\n" if text else "") + OPTIONS_HEAD + "\n" + "\n".join(f"- {o}" for o in turn["options"])
    return text


def _fact_cell(turn: dict) -> str:
    notes = [f"{NOTE_HEAD} {common.NOTE_NAMES.get(k, k)}" for k in turn.get("required_notes") or []]
    return "\n".join([*(turn.get("required_facts") or []), *notes])


def _as_of_cell(turn: dict) -> str:
    return f"{turn.get('as_of', '')} ({common.DATE_KIND_NAMES.get(turn.get('as_of_kind', ''), turn.get('as_of_kind', ''))})"


def _sort_key(row: dict, groups: list[str]):
    first = next((k for t in row["turns"] for k in t.get("required_nodes") or []), "")
    article = re.match(r"D(\d+)|PL(\d+)", precheck.path_of(first)) if first else None
    number = int(article.group(1) or article.group(2)) if article else 0
    return (groups.index(row["group"]) if row["group"] in groups else len(groups), precheck.doc_of(first), number, row["id"])


def pick_cross(rows: list[dict], count: int) -> list[str]:
    """About `count` questions for the second reviewer, taken in turn from each group."""
    by_group: dict[str, list[str]] = {}
    for row in rows:
        by_group.setdefault(row["group"], []).append(row["id"])
    picked: list[str] = []
    while len(picked) < min(count, len(rows)):
        for ids in by_group.values():
            if ids and len(picked) < count:
                picked.append(ids.pop(len(ids) // 2))
    return picked


def review_lines(rows: list[dict], trees, cross: set[str]) -> list[list[str]]:
    groups = list(common.SHARES)
    out = []
    for row in sorted(rows, key=lambda r: _sort_key(r, groups)):
        for n, turn in enumerate(row["turns"], 1):
            out.append(
                [
                    row["id"],
                    row["group"],
                    n,
                    turn.get("question", ""),
                    turn.get("ask_date", ""),
                    _answer_cell(turn),
                    _quote_cell(turn, trees),
                    _source_cell(turn, trees),
                    _as_of_cell(turn),
                    common.BEHAVIOUR_NAMES.get(turn.get("expected", ""), turn.get("expected", "")),
                    _fact_cell(turn),
                    "\n".join(turn.get("forbidden_facts") or []),
                    "",
                    "",
                    CROSS_MARK if row["id"] in cross else "",
                    "",
                ]
            )
    return out


def _rulings(path: Path) -> list[list[str]]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("|") and not re.match(r"^\|[\s\-|]+\|$", line):
            rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows


def export(rows: list[dict], trees, xlsx: Path, csv_path: Path, *, cross: list[str] | None = None, rulings: Path = RULINGS) -> None:
    lines = review_lines(rows, trees, set(cross or []))
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = REVIEW_SHEET
    _sheet_head(ws, REVIEW_COLUMNS, WIDTHS)
    for line in lines:
        ws.append(line)
        for cell in ws[ws.max_row]:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        if line[-2] == CROSS_MARK:
            ws.cell(ws.max_row, REVIEW_COLUMNS.index("Duyệt chéo") + 1).fill = CROSS_FILL
    verdict = DataValidation(type="list", formula1='"' + ",".join(VERDICTS) + '"', allow_blank=True)
    ws.add_data_validation(verdict)
    for column in ("Đúng/Sai/Sửa", "Duyệt chéo"):
        letter = openpyxl.utils.get_column_letter(REVIEW_COLUMNS.index(column) + 1)
        verdict.add(f"{letter}2:{letter}{max(ws.max_row, 2)}")

    table = _rulings(rulings)
    ruling = book.create_sheet(SHEETS[1])
    _sheet_head(ruling, table[0] if table else ["Kết luận pháp lý"], [5, 30, 70, 40, 18, 12])
    for line in table[1:]:
        ruling.append(line)
        for cell in ruling[ruling.max_row]:
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    confirmed = next((line for line in table[1:] if line and line[0] == "11"), [])
    rules = book.create_sheet(SHEETS[2])
    _sheet_head(rules, ["Nguyên tắc phần mềm dùng để chọn mốc ngày"], [110])
    for line in DATE_RULES:
        rules.append([line])
    rules.append([])
    conclusion = confirmed[3] if len(confirmed) > 3 else "chưa có kết luận"
    who = " ".join(x for x in confirmed[4:6] if x) if len(confirmed) > 4 else ""
    rules.append([f"Xác nhận ở điểm dừng duyệt hồ sơ (câu 11 trang 'Kết luận pháp lý'): {conclusion}" + (f"; {who}" if who else "")])

    scope = book.create_sheet(SHEETS[3])
    _sheet_head(scope, ["Văn bản", "Phiên bản trong kho", "Đăng tạm", "Mốc đã kiểm tra văn bản sửa đổi"], [40, 18, 12, 50])
    checked = next((line for line in table[1:] if line and line[0] == "12"), [])
    for doc, header in sorted(trees.headers.items()):
        scope.append(
            [
                f"{header.get('doc_type', '')} {doc}".strip(),
                header["version"]["number"],
                "có" if header.get("provisional") else "không",
                checked[3] if len(checked) > 3 else "chưa có kết luận",
            ]
        )
    scope.append([])
    scope.append([f"Kho thử, phiên bản {trees.kb_revision} ({trees.revision_status})"])
    scope.append(["Văn bản ngoài kho được dẫn chiếu:"])
    names = sorted({(r["value"].get("name") or r["value"].get("doc") or "").strip() for r in trees.relations.get("outside_kb", [])} - {""})
    for name in names:
        scope.append([f"- {name}"])
    xlsx.parent.mkdir(parents=True, exist_ok=True)
    book.save(xlsx)
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(REVIEW_COLUMNS)
        writer.writerows(lines)
    print(f"{xlsx}: {len(rows)} câu, {len(lines)} dòng, {len(cross or [])} câu duyệt chéo; {csv_path}")


# --- reading a corrected row back -------------------------------------------------------------------------------------------


def _node(text: str, trees, day: str) -> str | None:
    text = common.norm(text.lstrip("-").strip())
    if text in trees.labels:
        return trees.labels[text]
    key, _code = trees.address(text, day)
    return key


def _parse_sources(cell: str, trees, day: str) -> tuple[list[str], list[str], list[str]]:
    required, allowed, unknown, target = [], [], [], None
    for line in str(cell or "").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.rstrip(":").lower() == "bắt buộc":
            target = required
        elif line.rstrip(":").lower() == "được phép thêm":
            target = allowed
        else:
            key = _node(line, trees, day)
            (target if target is not None else required).append(key) if key else unknown.append(line)
    return required, allowed, unknown


def _parse_quotes(cell: str, trees, day: str) -> tuple[list[dict], list[str]]:
    quotes, unknown = [], []
    for block in re.split(r"\n\s*\n", str(cell or "").strip()):
        if not block.strip():
            continue
        m = re.match(r"^(?P<label>.+?):\s*«(?P<text>.*)»\s*$", block.strip(), re.DOTALL)
        key = _node(m["label"], trees, day) if m else None
        if key is None:
            unknown.append(block[:80])
            continue
        quotes.append({"node": key, "text": m["text"]})
    return quotes, unknown


def _corrected(turn: dict, cells: dict, trees) -> tuple[dict, list[str]]:
    """A turn read back from the cells of a Sửa row, and the cells that could not be read."""
    out, bad = dict(turn), []
    m = re.match(r"^\s*(\d{4}-\d{2}-\d{2})\s*\((.+)\)\s*$", str(cells.get("Mốc ngày áp dụng") or ""))
    names = {v: k for k, v in common.DATE_KIND_NAMES.items()} | {k: v for k, v in common.DATE_KINDS.items()}
    if m and m.group(2).strip().lower() in names:
        out["as_of"], out["as_of_kind"] = m.group(1), names[m.group(2).strip().lower()]
    else:
        bad.append("Mốc ngày áp dụng")
    day = out.get("as_of") or common.TODAY
    out["question"] = common.norm(str(cells.get("Câu hỏi") or ""))
    out["ask_date"] = common.norm(str(cells.get("Ngày hỏi") or ""))
    behaviour = common.norm(str(cells.get("Hành vi mong đợi") or "")).lower()
    if behaviour in common.BEHAVIOURS:
        out["expected"] = common.BEHAVIOURS[behaviour]
    else:
        bad.append("Hành vi mong đợi")
    answer, _, options = str(cells.get("Đáp án") or "").partition(OPTIONS_HEAD)
    out["answer"] = answer.strip()
    out["options"] = [common.norm(line.lstrip("-")) for line in options.splitlines() if common.norm(line.lstrip("-"))]
    out["required_nodes"], out["allowed_nodes"], unknown = _parse_sources(cells.get("Nguồn"), trees, day)
    if unknown:
        bad.append("Nguồn")
    out["quotes"], unknown = _parse_quotes(cells.get("Câu trích nguyên văn"), trees, day)
    if unknown:
        bad.append("Câu trích nguyên văn")
    notes = {v: k for k, v in common.NOTE_NAMES.items()}
    facts, out["required_notes"] = [], []
    for line in str(cells.get("Ý bắt buộc") or "").splitlines():
        line = common.norm(line)
        if line.lower().startswith(NOTE_HEAD):
            name = line[len(NOTE_HEAD) :].strip()
            out["required_notes"].append(notes.get(name, name))
        elif line:
            facts.append(line)
    out["required_facts"] = facts
    out["forbidden_facts"] = [common.norm(x) for x in str(cells.get("Ý cấm") or "").splitlines() if common.norm(x)]
    return out, bad


def read_review(xlsx: Path) -> dict[tuple[str, int], dict]:
    book = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    grid = list(book[REVIEW_SHEET].iter_rows(values_only=True))
    head = [str(c or "") for c in grid[0]]
    out = {}
    for values in grid[1:]:
        cells = {name: values[i] if i < len(values) else None for i, name in enumerate(head)}
        if cells.get("Mã câu"):
            out[(str(cells["Mã câu"]).strip(), int(cells.get("Lượt") or 1))] = cells
    return out


def import_review(
    xlsx: Path, draft: Path, trees, out: Path, *, reviewer: str, day: str, cross_reviewer: str = "", into: Path | None = None
) -> tuple[bool, list[dict]]:
    """Read the reviewed sheet into the approved set; (False, problems) and nothing written while a row is undecided or
    a corrected question fails the machine check."""
    problem = precheck.problem
    rows = precheck.read_rows(draft)
    review = read_review(xlsx)
    problems, kept, rejected = [], [], []
    for row in rows:
        verdicts, turns, meta = [], [], {"verdicts": [], "notes": [], "cross": [], "cross_notes": []}
        for n, turn in enumerate(row["turns"], 1):
            cells = review.get((row["id"], n))
            if cells is None:
                problems.append(problem(row["id"], n, "row_missing"))
                continue
            verdict = common.norm(str(cells.get("Đúng/Sai/Sửa") or "")).capitalize()
            cross = common.norm(str(cells.get("Duyệt chéo") or "")).capitalize()
            cross = "" if cross == CROSS_MARK.capitalize() else cross
            cross_note = common.norm(str(cells.get("Ghi chú duyệt chéo") or ""))
            if verdict not in VERDICTS:
                problems.append(problem(row["id"], n, "undecided", verdict))
                continue
            if cross and cross not in VERDICTS:
                problems.append(problem(row["id"], n, "cross_unreadable", cross))
            elif cross and cross != verdict and not cross_note:
                problems.append(problem(row["id"], n, "cross_without_conclusion"))
            verdicts.append(verdict)
            for field, value in (
                ("verdicts", verdict),
                ("notes", common.norm(str(cells.get("Ghi chú") or ""))),
                ("cross", cross),
                ("cross_notes", cross_note),
            ):
                meta[field].append(value)
            if verdict == "Sửa":
                corrected, bad = _corrected(turn, cells, trees)
                problems += [problem(row["id"], n, "cell_unreadable", column) for column in bad]
                turns.append(corrected)
            else:
                turns.append(turn)
        if len(verdicts) != len(row["turns"]):
            continue
        if "Sai" in verdicts:
            rejected.append(row["id"])
            continue
        meta.update(reviewer=reviewer, reviewed_on=day, cross_reviewer=cross_reviewer if any(meta["cross"]) else "")
        kept.append({**row, "turns": turns, "review": meta})
    if problems:
        return False, problems
    row_problems, _stats = precheck.check(kept, trees)
    if row_problems:
        return False, row_problems
    previous = precheck.read_rows(into) if into and into.exists() else []
    merged = {r["id"]: r for r in previous}
    merged.update({r["id"]: r for r in kept})
    for qid in rejected:
        merged.pop(qid, None)
    questions = sorted(merged.values(), key=lambda r: r["id"])
    set_problems, _stats = precheck.check(questions, trees, shares=precheck.default_shares("open"), set_checks=True)
    approved = {
        "format": precheck.FORMAT,
        "part": "open",
        "reviewer": reviewer,
        "cross_reviewer": cross_reviewer,
        "approved_on": day,
        "dataset_id": trees.dataset_id,
        "kb_revision": trees.kb_revision,
        "sources": precheck.source_stamp(trees),
        "complete": not set_problems,
        "set_problems": [f"{p['code']} {p['detail']}".strip() for p in set_problems],
        "rejected": rejected,
        "questions": questions,
    }
    out.write_text(json.dumps(approved, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    snap = precheck.snapshot(questions, trees)
    out.with_name("tree-at-approval.json").write_text(json.dumps(snap, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return True, set_problems


# --- the command ---------------------------------------------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    template = sub.add_parser("sealed-template", help="the empty workbook of the sealed part")
    template.add_argument("--out", type=Path, default=DEFAULT_OUT)
    out = sub.add_parser("export", help="the open part for the legal reviewer")
    out.add_argument("draft", type=Path)
    out.add_argument("--trees", type=Path, default=GOLD)
    out.add_argument("--xlsx", type=Path, default=GOLD / "gold-open-review.xlsx")
    out.add_argument("--csv", type=Path, default=GOLD / "gold-open-review.csv")
    out.add_argument("--cross", type=int, default=30)
    back = sub.add_parser("import", help="the reviewed sheet into the approved set")
    back.add_argument("xlsx", type=Path)
    back.add_argument("--draft", type=Path, required=True)
    back.add_argument("--trees", type=Path, default=GOLD)
    back.add_argument("--out", type=Path, default=GOLD / "gold-open-approved.json")
    back.add_argument("--into", type=Path, help="an approved set to add the reviewed questions to")
    back.add_argument("--reviewer", required=True)
    back.add_argument("--cross-reviewer", default="")
    back.add_argument("--date", default=date.today().isoformat())
    args = parser.parse_args()
    if args.command == "sealed-template":
        sealed_template(args.out)
        return 0
    trees = precheck.Trees.load(args.trees)
    if args.command == "export":
        rows = precheck.read_rows(args.draft)
        export(rows, trees, args.xlsx, args.csv, cross=pick_cross(rows, args.cross))
        return 0
    ok, problems = import_review(
        args.xlsx, args.draft, trees, args.out, reviewer=args.reviewer, day=args.date, cross_reviewer=args.cross_reviewer, into=args.into
    )
    for p in problems:
        print(f"{p['id']}#{p['turn']}: {p['code']}" + (f" ({p['detail']})" if p["detail"] else ""))
    print(
        f"đã ghi {args.out}" + (" (bộ câu còn thiếu, xem các dòng trên)" if ok and problems else "")
        if ok
        else "chưa ghi gì: sửa các dòng trên"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
