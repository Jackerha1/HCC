"""Fill the inputter's columns ("Đề nghị của AI", "Ghi chú của AI") of exported review workbooks.

    cd HCC-BE && uv run python ../HCC/scripts/legal-review/ai-suggest.py WORKBOOK.xlsx [WORKBOOK.xlsx ...]

Each proposal is checked against its source sentence: a number at the place the machine says, a phrase or an address
word for word in the sentence, a merged sentence whose changed words are exactly the phrases of the amending act. The
suggestion is "Đúng" when the check holds, "Cần xem" when it does not or cannot be checked this way, and "Cần người
quyết" when the row asks for a legal decision (a rule limited to a topic, an effect that depends on another law, "whole
or part", a reference or phrase the machine could not place, a default member). The note says what was checked. The
reviewer's columns ("Quyết định", "Giá trị sửa", "Ghi chú") are never written. The CSV files next to each workbook are
written again from it. Give the workbooks of all acts at once: merged sentences are checked against the phrase
amendments found in any of them.
"""

import csv
import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path

import openpyxl

RIGHT, LOOK, DECIDE = "Đúng", "Cần xem", "Cần người quyết"
CSV_NAMES = {
    "Hướng dẫn": "huong-dan",
    "Hồ sơ": "ho-so",
    "Quy tắc hiệu lực": "quy-tac-hieu-luc",
    "Địa chỉ sau sửa đổi": "dia-chi-sau-sua-doi",
    "Sửa đổi cụm từ": "sua-doi-cum-tu",
    "Câu đã ghép": "cau-da-ghep",
    "Nhãn đối tượng": "nhan-doi-tuong",
    "Nhóm gần trùng": "nhom-gan-trung",
    "Nhóm hành vi": "nhom-hanh-vi",
    "Ghi chú phạm vi": "ghi-chu-pham-vi",
    "Dẫn chiếu": "dan-chieu",
    "Phạt bổ sung, trừ điểm": "phat-bo-sung-tru-diem",
    "Dữ kiện số": "du-kien-so",
    "Ứng viên chủ đề": "ung-vien-chu-de",
    "Kiểu áp dụng": "kieu-ap-dung",
    "Mang sang": "mang-sang",
    "Cảnh báo": "canh-bao",
    "Lệch hai nguồn": "lech-hai-nguon",
    "Đính chính chờ duyệt": "dinh-chinh-cho-duyet",
}
TRANSITIONAL_WORDS = (
    "chuyển tiếp",
    "trước ngày",
    "đã được cấp",
    "tiếp tục",
    "đang thực hiện",
    "đang được thực hiện",
    "chưa thực hiện",
    "xảy ra và kết thúc",
    "đang có hiệu lực tại thời điểm",
)


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text or "")).strip().casefold()


def has(text: str, phrase: str) -> bool:
    return bool(phrase) and norm(phrase) in norm(text)


def date_words(iso: str) -> list[str]:
    y, m, d = (int(x) for x in iso.split("-"))
    return [f"ngày {dd} tháng {mm} năm {y}" for dd in {str(d), f"{d:02d}"} for mm in {str(m), f"{m:02d}"}]


def has_date(text: str, iso: str | None) -> bool:
    return bool(iso) and any(has(text, w) for w in date_words(iso))


def segment_words(path: str) -> list[str]:
    """'D32.K9a.b' -> ['Điều 32', 'khoản 9a', 'điểm b'] (the parts an address is written with)."""
    out = []
    for part in path.split("."):
        if m := re.fullmatch(r"D(\d+[a-zđ]?)", part):
            out.append(f"Điều {m.group(1)}")
        elif m := re.fullmatch(r"K(\d+[a-zđ]?)", part):
            out.append(f"khoản {m.group(1)}")
        elif re.fullmatch(r"[a-zđ]{1,2}\d?", part):
            out.append(f"điểm {part}")
    return out


def word_has(text: str, words: str) -> bool:
    """words as a whole word group ('điểm b' does not match 'điểm bổ sung')."""
    return bool(re.search(r"(?<!\w)" + re.escape(norm(words)) + r"(?!\w)", norm(text)))


def check_profile(kind: str, v: dict, text: str) -> tuple[str, str]:
    if kind == "signed_on":
        return (
            (RIGHT, f"ngày ký {v.get('date')} có trong câu gốc")
            if has_date(text, v.get("date"))
            else (LOOK, "không thấy ngày ký trong câu gốc")
        )
    if kind in ("issuer", "doc_number", "doc_type", "title", "signer"):
        value = v.get("text") or ""
        return (RIGHT, "giá trị có nguyên văn trong câu gốc") if has(text, value) else (LOOK, "giá trị không có nguyên văn trong câu gốc")
    if kind == "outside_kb":
        name = v.get("doc") or v.get("name") or ""
        return (
            (RIGHT, f"câu gốc dẫn «{name}», văn bản không có trong kho")
            if has(text, name)
            else (LOOK, f"không thấy «{name}» trong câu gốc")
        )
    if kind == "transitional":
        older = [d for d in v.get("outside_kb") or [] if has(text, d)]
        if older:
            return RIGHT, f"câu gốc nói cách áp dụng khi việc đã làm theo văn bản cũ {', '.join(older)}"
        found = [w for w in TRANSITIONAL_WORDS if has(text, w)]
        return (
            (RIGHT, f"câu gốc là quy định chuyển tiếp (có «{found[0]}»)") if found else (LOOK, "không thấy dấu hiệu chuyển tiếp trong câu")
        )
    if kind == "replaces":
        kept = ", ".join(v.get("kept") or [])
        return DECIDE, f"thay thế {v.get('doc')} từ {v.get('from')}; phần còn giữ: {kept or 'không'} — người duyệt đối chiếu với câu gốc"
    return LOOK, "loại hồ sơ không có kiểm tự động"


def check_rule(v: dict, status: str, text: str) -> tuple[str, str]:
    if status == "needs_scope":
        return (
            DECIDE,
            f"quy tắc theo chủ đề «{v.get('topic')}»: chọn nút ở trang Ứng viên chủ đề ({len(v.get('candidates') or [])} ứng viên)",
        )
    if status == "depends_on_other_law":
        return DECIDE, f"hiệu lực phụ thuộc văn bản khác: {v.get('depends')}"
    if v.get("partial"):
        return DECIDE, f"câu chỉ áp dụng cho phần liên quan của {len(v['partial'])} nút: ghi Cả nút / Một phần nút ở trang Kiểu áp dụng"
    if v.get("repeal") or (has(text, "bãi bỏ") and v.get("end") and not v.get("start")):
        if has(text, "bãi bỏ"):
            return RIGHT, f"câu gốc bãi bỏ {len(v.get('scope') or [])} nút; hết hiệu lực từ ngày văn bản sửa có hiệu lực ({v.get('end')})"
    dates = [d for d in (v.get("start"), v.get("end")) if d]
    missing = [d for d in dates if not has_date(text, d)]
    if missing:
        return LOOK, f"không thấy ngày {', '.join(missing)} trong câu gốc"
    if v.get("default"):
        exc = ", ".join(v.get("except") or []) or "không"
        return RIGHT, f"mốc hiệu lực chung {v.get('start')} có trong câu gốc; trừ: {exc}"
    return RIGHT, f"ngày {', '.join(dates)} có trong câu gốc; phạm vi {len(v.get('scope') or [])} nút"


def check_amendment(v: dict, text: str) -> tuple[str, str]:
    words = segment_words(v.get("address") or "")
    found = [w for w in words if word_has(text, w)]
    outside = v.get("replaced") == "outside_kb"
    tail = f"; sửa văn bản ngoài kho {v.get('doc')}: nút giữ cờ không dùng để trả lời" if outside else ""
    if found:
        return RIGHT, f"địa chỉ {v.get('doc')} {v.get('address')} ({v.get('op')}): câu gốc có «{found[-1]}»{tail}"
    return LOOK, f"không thấy phần nào của địa chỉ {v.get('address')} trong câu gốc{tail}"


def check_phrase(v: dict, status: str, text: str) -> tuple[str, str]:
    if status == "to_human":
        return DECIDE, f"máy chưa đặt được cụm vào nút ({v.get('reason') or 'không rõ'}): người duyệt chỉ nút"
    op = v.get("op")
    if op == "repeal":
        return (RIGHT, "câu gốc bãi bỏ đúng nút này") if has(text, "bãi bỏ") else (LOOK, "không thấy «bãi bỏ» trong câu gốc")
    pieces = [p for p in (v.get("old"), v.get("new")) if p]
    missing = [p for p in pieces if not has(text, p)]
    if missing:
        return LOOK, "cụm không có nguyên văn trong câu gốc: " + " / ".join(f"«{p}»" for p in missing)
    return RIGHT, f"{op}: «{v.get('old') or ''}» → «{v.get('new') or ''}» ở {v.get('target')}, cụm có nguyên văn trong câu gốc"


def apply_edit(text: str, edit: dict) -> str:
    old, new, op = edit.get("old") or "", edit.get("new") or "", edit.get("op")
    if not old or old not in text:
        return text
    if op == "replace":
        return text.replace(old, new, 1)
    if op == "insert_after":
        return text.replace(old, old + new, 1)
    if op == "insert_before":
        return text.replace(old, new + " " + old, 1)
    if op == "delete":
        return text.replace(old, "", 1)
    return text


def squeeze(text: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", text or "")).replace("“", '"').replace("”", '"')


def check_merged(v: dict, text: str, edits: dict[str, list[dict]]) -> tuple[str, str]:
    """Merge the sentence again from the phrase amendments of the node, independently of the machine that proposed it, and
    compare (spaces aside: the amending act does not say where a space goes around an inserted phrase)."""
    known = edits.get(v.get("node") or "", [])
    if not known:
        return LOOK, "không tìm thấy dòng sửa cụm từ cho nút này"
    again = text
    for edit in known:
        again = apply_edit(again, edit)
    ops = "; ".join(f"{e.get('op')} «{e.get('old')}» → «{e.get('new') or ''}»" for e in known)
    if squeeze(again) == squeeze(v.get("text") or ""):
        return RIGHT, f"ghép lại độc lập từ {len(known)} dòng sửa cụm từ ra đúng câu này ({ops})"
    before, after = norm(again).split(" "), norm(v.get("text") or "").split(" ")
    diff = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=before, b=after, autojunk=False).get_opcodes():
        if op != "equal":
            diff.append(f"«{' '.join(before[i1:i2])}» / «{' '.join(after[j1:j2])}»")
    return LOOK, f"ghép lại độc lập ({ops}) khác câu đề xuất ở: " + "; ".join(diff[:4])


def check_reference(v: dict, status: str, text: str) -> tuple[str, str]:
    if status == "to_human":
        return DECIDE, f"máy không đặt được dẫn chiếu «{v.get('ref')}»: {v.get('reason')}"
    ref = v.get("ref") or ""
    keys = ", ".join(v.get("keys") or []) or v.get("doc") or v.get("name") or ""
    return (RIGHT, f"dẫn chiếu «{ref}» có trong câu gốc → {keys}") if has(text, ref) else (LOOK, f"không thấy «{ref}» trong câu gốc")


def check_companion(v: dict, text: str) -> tuple[str, str]:
    missing = []
    for key in v.get("behaviours") or []:
        words = segment_words(key.partition("#")[2])
        if not all(word_has(text, w) for w in words[1:] or words):
            missing.append(key)
    if missing:
        return LOOK, f"câu gốc không nêu rõ: {', '.join(missing)}"
    return RIGHT, f"{v.get('kind')}: câu gốc nêu đủ {len(v.get('behaviours') or [])} hành vi"


def check_fact(v: dict, text: str) -> tuple[str, str]:
    spans, values = v.get("spans") or [], v.get("values") or []
    if spans and len(spans) == len(values) and all(text[a:b] == value for (a, b), value in zip(spans, values, strict=True)):
        return RIGHT, f"số {', '.join(values)} {v.get('unit') or ''} đúng vị trí trong câu gốc".rstrip()
    if values and all(has(text, value) for value in values):
        return RIGHT, f"số {', '.join(values)} có trong câu gốc"
    return LOOK, "số không có đúng vị trí trong câu gốc"


def check_label(label: str, text: str) -> tuple[str, str]:
    """A label names a group of subjects ("xe đạp, xe thô sơ"): each part's words must all be in the article's heading."""
    if label.endswith("(chung)"):
        return LOOK, "nhãn chung cho Điều không nêu đối tượng riêng: xác nhận Điều này áp cho mọi người có giấy phép lái xe"
    words = set(re.findall(r"\w+", norm(text)))
    parts = [p.strip() for p in label.split(",") if p.strip()]
    missing = [p for p in parts if not set(re.findall(r"\w+", norm(p))) <= words]
    if missing:
        return LOOK, f"tên Điều không nói tới: {', '.join(missing)}"
    return RIGHT, f"tên Điều nói tới {', '.join(parts)}"


def suggest(kind: str, v: dict, status: str, text: str, edits: dict) -> tuple[str, str]:
    if kind in ("issuer", "doc_number", "signed_on", "doc_type", "title", "signer", "outside_kb", "transitional", "replaces"):
        return check_profile(kind, v, text)
    if kind == "effect_rule":
        return check_rule(v, status, text)
    if kind == "amendment":
        return check_amendment(v, text)
    if kind == "phrase_edit":
        return check_phrase(v, status, text)
    if kind == "merged_text":
        return check_merged(v, text, edits)
    if kind == "subject_label":
        return check_label(v.get("label") or "", text)
    if kind == "near_duplicate":
        return (
            DECIDE,
            f"nút gần trùng ở {', '.join(v.get('articles') or [])}: xác nhận nhóm và chọn thành viên mặc định"
            " (hoặc để trống để luôn hỏi lại)",
        )
    if kind == "behaviour_group":
        return LOOK, f"nhóm «{v.get('name')}» gom theo cụm {v.get('keywords')}: xác nhận từng vai trong nhóm"
    if kind == "scope_note":
        return LOOK, "ghi chú soạn sẵn trong scope-notes-seed.csv: xác nhận câu chữ và phạm vi"
    if kind == "reference":
        return check_reference(v, status, text)
    if kind == "companion":
        return check_companion(v, text)
    if kind == "fact":
        return check_fact(v, text)
    return LOOK, "loại đề xuất không có kiểm tự động"


def header_of(ws) -> dict[str, int]:
    return {str(c.value): i + 1 for i, c in enumerate(ws[1]) if c.value is not None}


def phrase_edits(books) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for book in books:
        if "Sửa đổi cụm từ" not in book.sheetnames:
            continue
        ws = book["Sửa đổi cụm từ"]
        h = header_of(ws)
        for row in range(2, ws.max_row + 1):
            raw = ws.cell(row, h["Nội dung đề xuất"]).value
            if raw:
                value = json.loads(raw)
                out.setdefault(value.get("target") or "", []).append(value)
    return out


def write_csvs(book, folder: Path) -> None:
    for ws in book.worksheets:
        name = CSV_NAMES.get(ws.title)
        if not name:
            continue
        with open(folder / f"{name}.csv", "w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh)
            for row in ws.iter_rows(values_only=True):
                writer.writerow(["" if c is None else c for c in row])


def main(paths: list[str]) -> int:
    books = [(Path(p), openpyxl.load_workbook(p)) for p in paths]
    edits = phrase_edits([b for _, b in books])
    for path, book in books:
        tally: dict[str, dict[str, int]] = {}
        for ws in book.worksheets:
            h = header_of(ws)
            if "Đề nghị của AI" not in h or "Nội dung đề xuất" not in h:
                continue
            for row in range(2, ws.max_row + 1):
                raw = ws.cell(row, h["Nội dung đề xuất"]).value
                if not raw:
                    continue
                kind = str(ws.cell(row, h["Loại"]).value or "")
                status = str(ws.cell(row, h["Trạng thái máy"]).value or "")
                text = str(ws.cell(row, h["Câu gốc"]).value or "")
                verdict, note = suggest(kind, json.loads(raw), status, text, edits)
                ws.cell(row, h["Đề nghị của AI"], verdict)
                ws.cell(row, h["Ghi chú của AI"], note)
                tally.setdefault(ws.title, {}).setdefault(verdict, 0)
                tally[ws.title][verdict] += 1
        book.save(path)
        write_csvs(book, path.parent)
        print(path.name)
        for sheet, counts in tally.items():
            print(f"  {sheet}: " + ", ".join(f"{k} {n}" for k, n in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
