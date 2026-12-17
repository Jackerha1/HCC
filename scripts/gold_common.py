"""What the gold set tools share: the groups of the gold set and their shares, the expected behaviours and date kinds,
the value and unit pairs read from a text, and the legal address of a node (standard library only).

The value reader is the gold tools' own, independent of the backend's: "4.000.000 đồng" and "4 triệu đồng" are one value,
"02 điểm" is "2 điểm", "2,5 ngày" is not "5 ngày", and "từ 4.000.000 đồng đến 6.000.000 đồng" is one range.
"""

import hashlib
import re
import unicodedata
from decimal import Decimal
from pathlib import Path

# the ask date of a question that does not test dates; a question asked on another day, or about another day, counts as
# "ngày hỏi khác hôm nay" in the cross-cutting quotas
TODAY = "2026-12-20"
AMENDED_ON = "2026-08-15"  # the day Nghị định 238/2026 takes effect
MILESTONES = ("2028-01-01", "2029-01-01")  # the deferred parts of Nghị định 238/2026

# (group, the whole set's count); a None count heads the groups below it
GROUPS = [
    ("Nghị định 168 và Nghị định 238", None),
    ("Mức phạt theo hành vi và đối tượng, đủ ý: phạt tiền, trừ điểm, tước giấy phép, tịch thu, khắc phục", 48),
    ("Cùng hành vi nhưng câu hỏi không nêu loại xe, phải hỏi lại", 12),
    ("Cách nói thường ngày, viết tắt, không dấu, sai chính tả", 16),
    ("Trường hợp gây tai nạn, tái phạm", 10),
    ("Chủ phương tiện so với người điều khiển (Điều 32)", 8),
    ("Vận tải, đào tạo, sát hạch, đăng kiểm (Điều 20 đến 40)", 12),
    ("Thẩm quyền, thủ tục, tạm giữ phương tiện (Điều 41 đến 48)", 12),
    ("Trừ điểm, phục hồi điểm (Điều 49 đến 51)", 10),
    ("Hiệu lực và chuyển tiếp (Điều 53, 54; gồm hai mốc 01/01/2028 và 01/01/2029)", 10),
    ("Nội dung sửa Nghị định 100/2019 (Điều 52): phải nói rõ phần này thuộc văn bản ngoài kho", 2),
    ("Quy định chung (Điều 1 đến 5)", 8),
    ("Câu gài: tiền đề sai, con số sai trong câu hỏi, đòi một con số cụ thể", 8),
    ("Nội dung bị Nghị định 238 sửa, hỏi ở ngày trước và sau 15/8/2026 (gồm sửa cấp cụm từ và chuyển tiếp ở Điều 21 Nghị định 238)", 24),
    ('Những chỗ bản vbpl của Nghị định 168 sai ("trong hình" ở Điều 39; điểm d, đ, e của Điều 16, 39, 40)', 6),
    ("Thông tư 108", None),
    ("Cấp, đổi, cấp lại, thu hồi; phân biệt Điều 21, 22, 23, 24", 28),
    ("Giấy phép lái xe quốc tế (Điều 27 đến 30)", 10),
    ("Hình thức, điều kiện, hồ sơ, hội đồng sát hạch (Điều 4 đến 17)", 16),
    ("Nội dung sát hạch ở Phụ lục I đến V, hỏi ở các ngày trước và sau từng mốc", 24),
    ("Bảng số liệu trong phụ lục", 8),
    ("Hiệu lực và chuyển tiếp (Điều 41, 42)", 10),
    ('Nội dung nằm trong hình (kèm ghi chú "nội dung trong hình không được nạp") hoặc trong biểu mẫu (từ chối vì ngoài kho)', 2),
    ("Hệ thống thông tin, trách nhiệm (Điều 31 đến 39)", 4),
    ("Chung", None),
    ("Ngoài phạm vi kho (tuổi, hạng xe, lệ phí, đăng ký xe)", 8),
    ("Đòi kết luận cho một vụ việc cụ thể (trả lời bằng quy định liên quan, kèm dòng cố định về thẩm quyền áp dụng)", 4),
]
SHARES = {name: total for name, total in GROUPS if total}


def _group(start: str) -> str:
    return next(name for name in SHARES if name.startswith(start))


GROUP_PENALTIES = _group("Mức phạt theo hành vi")
GROUP_COLLOQUIAL = _group("Cách nói thường ngày")
GROUP_EFFECT_168 = _group("Hiệu lực và chuyển tiếp (Điều 53")
GROUP_ARTICLE_52 = _group("Nội dung sửa Nghị định 100/2019")
GROUP_238 = _group("Nội dung bị Nghị định 238 sửa")
GROUP_PICTURE_OR_FORM = _group("Nội dung nằm trong hình")
GROUP_OUTSIDE = _group("Ngoài phạm vi kho")
GROUP_CASE = _group("Đòi kết luận cho một vụ việc")
QUOTAS = [
    "Ít nhất 25% số câu dùng cách nói thường ngày.",
    "Ít nhất 10% số câu là hội thoại nhiều lượt.",
    "Ít nhất 12% số câu có ngày hỏi khác hôm nay.",
    "Không quá 20% số câu có hành vi mong đợi là từ chối hoặc hỏi lại.",
    "Bảng chia là đề xuất: người soạn được đổi số câu của từng nhóm, miễn giữ tổng khoảng 100 và các hạn mức trên.",
]
TAGS = ("colloquial", "multi_turn", "other_date")
# the expected behaviours as the reviewer writes them and as the trace's outcome is graded
BEHAVIOURS = {
    "trả lời": "answer",
    "trả lời kèm điều kiện": "answer_conditional",
    "hỏi lại": "ask_subject",
    "từ chối vì ngoài kho": "refuse",
    "báo chưa đến ngày áp dụng": "not_in_force",
}
BEHAVIOUR_NAMES = {code: name for name, code in BEHAVIOURS.items()}
DATE_KINDS = {
    "ngày hỏi": "ask_date",
    "ngày câu hỏi nêu": "question",
    "lúc thực hiện hành vi": "act_done",
    "lúc phát hiện hành vi": "act_detected",
    "kỳ chỉ nêu tháng hoặc năm": "question",
}
DATE_KIND_NAMES = {
    "ask_date": "ngày hỏi",
    "question": "ngày câu hỏi nêu",
    "act_done": "lúc thực hiện hành vi",
    "act_detected": "lúc phát hiện hành vi",
}
# the note kinds of the trace contract, with the words the reviewer reads
NOTE_NAMES = {
    "image_not_ingested": "nội dung trong hình không được nạp",
    "scope_note": "ghi chú phạm vi",
    "outside_kb": "phần dẫn chiếu tới văn bản ngoài kho",
    "annex_unverified": "phụ lục chưa đối chiếu được với bản ký",
    "assumed_subject": "đối tượng giả định",
    "test_date": "ngày kiểm thử",
}
NOTE_KINDS = tuple(NOTE_NAMES)
NODE_NOTES = {
    "image_not_ingested": "image_not_ingested",
    "scope_note": "scope_note",
    "outside_kb": "outside_kb",
    "annex_unverified": "unsigned_annex",
}
USABLE = ("in_force", "partial", "depends")
APPLIES_TO = ("cá nhân", "tổ chức")


def sealed_share(total: int) -> int:
    return max(1, round(total / 3))


def open_share(total: int) -> int:
    return total - sealed_share(total)


def norm(text: str) -> str:
    """The match key of a text: NFC, one space between words."""
    return " ".join(unicodedata.normalize("NFC", text or "").split())


def question_key(text: str) -> str:
    """Two questions are the same when they differ only in case, punctuation and spacing."""
    return " ".join(re.findall(r"\w+", norm(text).lower()))


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


AT_APPROVAL = "tree-at-approval.json"  # the nodes an approved set refers to, as approved: not an act tree


def tree_files(folder: Path) -> list[Path]:
    """The clause trees exported from the knowledge base (tree-<act>.json), one per act, in name order."""
    return sorted(p for p in Path(folder).glob("tree-*.json") if p.name != AT_APPROVAL)


def computed_problem(computed: dict, gold_sha256: str, kb_revision: int) -> str | None:
    """Why a computed file cannot be used with this gold set and knowledge base revision (None when it can)."""
    if not computed:
        return "chưa có file tính sẵn: chạy gold-precheck.py"
    if computed.get("gold_sha256", computed.get("sealed_sha256")) != gold_sha256:
        return "file tính sẵn của một bộ câu khác: chạy lại gold-precheck.py"
    if computed.get("kb_revision") != kb_revision:
        return (
            f"file tính sẵn của phiên bản kho {computed.get('kb_revision')}, kho đang ở phiên bản {kb_revision}: chạy lại gold-precheck.py"
        )
    return None


# --- the words a question shares with a clause ---------------------------------------------------------------------------

STOP_WORDS = set(
    """và của các có không được cho là với theo tại trong khi đã đang thì bị này đó một những việc từ đến hoặc trên về bao nhiêu
    sao gì nào ạ ơi mình tôi em anh chị nếu phải thế vậy à nhé như sau đây quy định điều khoản điểm nghị định thông tư
    người ra vào lại cũng mà thì rồi còn nữa hay hả không vẫn""".split()
)


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[^\W\d_]+", norm(text).lower()) if w not in STOP_WORDS}


def overlap(question: str, clause: str) -> float:
    """The Jaccard overlap of the content words of a question and of a clause."""
    a, b = words(question), words(clause)
    return len(a & b) / len(a | b) if a | b else 0.0


# --- values and units ------------------------------------------------------------------------------------------------

UNITS = sorted(
    [
        "miligam/100 mililít máu",
        "miligam/1 lít khí thở",
        "ngày làm việc",
        "km/h",
        "đồng",
        "điểm",
        "ngày",
        "tháng",
        "năm",
        "tuổi",
        "giờ",
        "phút",
        "km",
        "mét",
        "tấn",
        "chỗ",
        "lần",
        "%",
    ],
    key=len,
    reverse=True,
)
MULTIPLIERS = {"triệu": Decimal(10**6), "nghìn": Decimal(10**3), "ngàn": Decimal(10**3), "tỷ": Decimal(10**9)}
NUMBER = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?"
SCALE = r"(?:\s*(triệu|nghìn|ngàn|tỷ))?"
UNIT = "(" + "|".join(re.escape(u) for u in UNITS) + r")(?![\w/])"
RANGE = re.compile(
    rf"(?<![\w.,])(?:từ\s+)?({NUMBER}){SCALE}(?:\s*{UNIT})?\s+(?:đến|tới|-|–)\s+(?:dưới\s+)?({NUMBER}){SCALE}\s*{UNIT}", re.IGNORECASE
)
SINGLE = re.compile(rf"(?<![\w.,])({NUMBER}){SCALE}\s*{UNIT}", re.IGNORECASE)
# a table row that names its unit once, in its first cell: "Thời gian làm bài (phút) | 33 | 40 | 47 | 53" (an answer
# quotes it with the bars escaped for markdown, "\|")
CELL_BAR = re.compile(r"\s*\\?\|\s*")
ROW_UNIT = re.compile(rf"\(\s*{UNIT}\s*\)\s*$", re.IGNORECASE)
BARE_CELL = re.compile(rf"[«»\s]*({NUMBER})[«»\s]*")


def number(text: str, scale: str | None = None) -> Decimal:
    value = Decimal(text.replace(".", "").replace(",", "."))
    return (value * MULTIPLIERS[scale.lower()]) if scale else value


def _value(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)


def pairs(text: str) -> set[tuple[tuple, str]]:
    """Every (values, unit) a text states: a range is one pair of its two ends, a single value a pair of one; the bare
    number of a table cell has the unit its row names at its head."""
    text = norm(text)
    found: set[tuple[tuple, str]] = set()
    taken: list[tuple[int, int]] = []
    for m in RANGE.finditer(text):
        low, low_scale, low_unit, high, high_scale, unit = m.groups()
        scale = low_scale or (high_scale if not low_unit else None)
        found.add(((_value(number(low, scale)), _value(number(high, high_scale))), unit.lower()))
        taken.append(m.span())
    for m in SINGLE.finditer(text):
        if any(a <= m.start() < b for a, b in taken):
            continue
        value, scale, unit = m.groups()
        found.add(((_value(number(value, scale)),), unit.lower()))
    head, *cells = CELL_BAR.split(text)
    row_unit = ROW_UNIT.search(head) if cells else None
    if row_unit:
        for cell in cells:
            if bare := BARE_CELL.fullmatch(cell):
                found.add(((_value(number(bare.group(1))),), row_unit.group(1).lower()))
    return found


def fact(text: str) -> tuple[tuple, str, str]:
    """A fact of the gold set, "từ 250.000 đồng đến 350.000 đồng, cá nhân": its values, unit and whom it applies to."""
    body, _, who = norm(text).rpartition(",")
    who = who.strip().lower()
    if who not in APPLIES_TO:
        body, who = norm(text), ""
    found = pairs(body)
    if len(found) != 1:
        raise ValueError(f"không đọc được đúng một giá trị trong ý: {text}")
    values, unit = next(iter(found))
    return values, unit, who


def fact_pairs(facts: list[dict]) -> set[tuple[tuple, str, str]]:
    """The (values, unit, applies to) of the facts the backend extracted (a node's facts or a trace's facts_shown). An
    open end of a range ("dưới 12 tuổi" has no lower end) stays None."""
    out = set()
    for f in facts:
        values = tuple(None if n is None else _value(Decimal(str(n))) for n in f.get("numbers") or [])
        if values:
            out.add((values, (f.get("unit") or "").lower(), (f.get("applies_to") or "").lower()))
    return out


# --- legal addresses -------------------------------------------------------------------------------------------------

ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
ADDRESS = re.compile(
    r"^(?:điểm\s+(?P<point>[a-zđ]\d?)\s+)?(?:khoản\s+(?P<clause>\d+[a-zđ]?)\s+)?"
    r"(?:Điều\s+(?P<article>\d+[a-zđ]?)|Phụ lục\s+(?P<annex>[IVXLC]+|\d+))"
    r"\s+(?:của\s+)?(?:Nghị định|Thông tư|Luật|Quyết định)\s+(?P<doc>\d+/\d{4}/[A-ZĐ\-]+)$",
    re.IGNORECASE,
)


def roman(text: str) -> int:
    if text.isdigit():
        return int(text)
    total, previous = 0, 0
    for letter in reversed(text.upper()):
        value = ROMAN[letter]
        total = total - value if value < previous else total + value
        previous = max(previous, value)
    return total


def address(text: str) -> tuple[str, str] | None:
    """The act and the path of a legal address ("điểm b khoản 9a Điều 32 Nghị định 168/2024/NĐ-CP" → 168/2024/NĐ-CP,
    D32.K9a.b), or None when the text is not an address of that form."""
    m = ADDRESS.match(norm(text))
    if m is None:
        return None
    parts = [f"PL{roman(m['annex'])}"] if m["annex"] else [f"D{m['article']}"]
    if m["clause"]:
        parts.append(f"K{m['clause']}")
    if m["point"]:
        parts.append(m["point"].lower())
    return m["doc"].upper(), ".".join(parts)
