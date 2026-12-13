"""Convert legal .docx (or saved .html) files into Dify-ready .txt files, one parent chunk per article.

Each parent chunk starts with a context header (document, chapter, article) so that
retrieved text always carries its citation. Parent chunks are separated by SEPARATOR,
which must match the parent segmentation separator configured in Dify.

usage: uv run --with python-docx python3 -I build-kb-docs.py <docs_dir> <out_dir>

A .html source is the document body as the national legal database (vbpl.vn) renders it: paragraphs
are read from block elements and tables become "| a | b |" rows, the same as for a .docx.
"""

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import docx
from docx.table import Table
from docx.text.paragraph import Paragraph

SEPARATOR = "\n§§§\n"
MAX_CHARS = 3500  # keeps a parent chunk well under Dify's 4000-token limit

# file prefix -> (citation, title, effective-date note)
DOCS = {
    "36_2024_QH15": (
        "Luật Trật tự, an toàn giao thông đường bộ số 36/2024/QH15 ngày 27/6/2024",
        "Luật Trật tự, an toàn giao thông đường bộ",
        "hiệu lực từ 01/01/2025 (khoản 3 Điều 10 từ 01/07/2026); một số điều đã được sửa đổi, bổ sung bởi Luật 118/2025/QH15 (hiệu lực 01/07/2026)",
    ),
    "94_2026_ND-CP": (
        "Nghị định 94/2026/NĐ-CP ngày 31/3/2026 của Chính phủ",
        "Quy định về hoạt động đào tạo và sát hạch lái xe",
        "hiệu lực từ 01/07/2026, thay thế Nghị định 160/2024/NĐ-CP",
    ),
    "12_2025_TT-BCA": (
        "Thông tư 12/2025/TT-BCA ngày 28/02/2025 của Bộ Công an",
        "Quy định về sát hạch, cấp giấy phép lái xe; cấp, sử dụng giấy phép lái xe quốc tế",
        "hết hiệu lực từ 01/07/2026, thay thế bởi Thông tư 108/2026/TT-BCA; riêng khoản 1, 2, 3 Điều 4 (nội dung sát hạch) "
        "còn hiệu lực đến hết 28/02/2027; kho chỉ giữ Điều 4",
    ),
    "108_2026_TT-BCA": (
        "Thông tư 108/2026/TT-BCA ngày 29/6/2026 của Bộ Công an",
        "Quy định về sát hạch, cấp giấy phép lái xe; cấp, sử dụng giấy phép lái xe quốc tế",
        "hiệu lực từ 01/07/2026 (nội dung sát hạch tại khoản 4 Điều 4 áp dụng từ 01/03/2027); thay thế Thông tư 12/2025/TT-BCA",
    ),
    "118_2025_QH15": (
        "Luật 118/2025/QH15 ngày 10/12/2025 của Quốc hội",
        "Sửa đổi, bổ sung một số điều của 10 luật có liên quan đến an ninh, trật tự",
        "hiệu lực từ 01/07/2026 (điểm a khoản 20 Điều 7 từ 01/01/2026); kho chỉ có Điều 7 (sửa đổi, bổ sung Luật Trật tự, "
        "an toàn giao thông đường bộ) và Điều 11",
    ),
    "154_2025_TT-BTC": (
        "Thông tư 154/2025/TT-BTC ngày 31/12/2025 của Bộ Tài chính",
        "Quy định mức thu, chế độ thu, nộp phí sát hạch lái xe, lệ phí cấp bằng, chứng chỉ được hoạt động trên các loại "
        "phương tiện và lệ phí đăng ký, cấp biển xe máy chuyên dùng",
        "hiệu lực từ 01/01/2026; thay thế Thông tư 37/2023/TT-BTC",
    ),
    "14_2025_TT-BXD": (
        "Thông tư 14/2025/TT-BXD ngày 30/6/2025 của Bộ Xây dựng",
        "Quy định về đào tạo lái xe; bồi dưỡng, kiểm tra, cấp chứng chỉ bồi dưỡng kiến thức pháp luật về giao thông đường bộ",
        "hiệu lực từ 01/09/2025; một số điều và phụ lục đã được sửa đổi, bổ sung, thay thế bởi Thông tư 17/2026/TT-BXD",
    ),
    "17_2026_TT-BXD": (
        "Thông tư 17/2026/TT-BXD ngày 29/4/2026 của Bộ Xây dựng",
        "Sửa đổi, bổ sung một số điều của Thông tư 14/2025/TT-BXD về đào tạo lái xe",
        "hiệu lực từ 01/07/2026",
    ),
    "107_2026_TT-BCA": (
        "Thông tư 107/2026/TT-BCA ngày 29/6/2026 của Bộ Công an (QCVN 15:2026/BCA)",
        "Quy chuẩn kỹ thuật quốc gia về Trung tâm sát hạch lái xe cơ giới đường bộ",
        "hiệu lực từ 01/07/2026",
    ),
    "79_2024_TT-BCA": (
        "Thông tư 79/2024/TT-BCA ngày 15/11/2024 của Bộ Công an",
        "Quy định về cấp, thu hồi chứng nhận đăng ký xe, biển số xe cơ giới, xe máy chuyên dùng",
        "hiệu lực từ 01/01/2025; một số điều đã được sửa đổi, bổ sung bởi Thông tư 13/2025/TT-BCA, Thông tư 51/2025/TT-BCA "
        "và Thông tư 62/2026/TT-BCA",
    ),
    "13_2025_TT-BCA": (
        "Thông tư 13/2025/TT-BCA ngày 28/02/2025 của Bộ Công an",
        "Sửa đổi, bổ sung một số điều của các thông tư quy định về trật tự, an toàn giao thông đường bộ, đường sắt và đường thủy nội địa",
        "hiệu lực từ 01/03/2025; kho chỉ có Điều 12 (sửa đổi, bổ sung Thông tư 79/2024/TT-BCA về đăng ký xe) và Điều 14",
    ),
    "51_2025_TT-BCA": (
        "Thông tư 51/2025/TT-BCA ngày 30/6/2025 của Bộ Công an",
        "Sửa đổi, bổ sung một số điều của Thông tư 79/2024/TT-BCA về cấp, thu hồi chứng nhận đăng ký xe, biển số xe",
        "hiệu lực từ 01/07/2025",
    ),
    "62_2026_TT-BCA": (
        "Thông tư 62/2026/TT-BCA ngày 18/5/2026 của Bộ Công an",
        "Quy định về phân cấp, cắt giảm, đơn giản hóa thủ tục hành chính thuộc phạm vi quản lý của Bộ Công an",
        "hiệu lực từ 18/5/2026; kho chỉ có Điều 1, 2, Điều 7 (sửa đổi, bổ sung Thông tư 79/2024/TT-BCA về đăng ký xe) và Điều 9",
    ),
    "155_2025_TT-BTC": (
        "Thông tư 155/2025/TT-BTC ngày 31/12/2025 của Bộ Tài chính",
        "Quy định mức thu, chế độ thu, nộp, miễn lệ phí đăng ký, cấp biển phương tiện giao thông",
        "hiệu lực từ 01/01/2026",
    ),
}

# file prefix -> the only articles to keep (plus the preamble), for documents that mostly amend other topics
ONLY_ARTICLES = {
    "13_2025_TT-BCA": {12, 14},  # the rest amends railway, waterway, patrol and police-internal circulars
    "62_2026_TT-BCA": {1, 2, 7, 9},  # the rest covers weapons, seals and fire safety
    "118_2025_QH15": {7, 11},  # the rest amends nine other laws
    "12_2025_TT-BCA": {4},  # replaced by Thông tư 108/2026 except khoản 1-3 Điều 4, in force until 28/02/2027
}

RE_CHAPTER = re.compile(r"^(Chương|CHƯƠNG)\s+[IVXLC\d]+\b")
RE_SECTION = re.compile(r"^Mục\s+\d+\b")
RE_ARTICLE = re.compile(r"^Điều\s+\d+[a-z]?\.")
RE_ARTICLE_NUMBER = re.compile(r"^Điều\s+(\d+)\.")  # "Điều 11a." (an inserted article) is not Điều 11
RE_ANNEX = re.compile(r"^(PHỤ LỤC|Phụ lục)\b")
RE_QCVN_L1 = re.compile(r"^\d+\.\s+[A-ZĐÂĂÊÔƠƯÁÀẢÃẠ ,]+$")  # "2. QUY ĐỊNH KỸ THUẬT"
RE_QCVN_L2 = re.compile(r"^\d+\.\d+\.\s+\S")  # "2.1. Sân sát hạch"


def iter_blocks(document):
    """Yield paragraph texts and rendered tables in body order."""
    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = Paragraph(child, document).text.strip()
            if text:
                yield "p", text
        elif tag == "tbl":
            rows = []
            for row in Table(child, document).rows:
                cells, seen = [], set()
                for cell in row.cells:  # merged cells repeat; keep each once
                    if id(cell._tc) in seen:
                        continue
                    seen.add(id(cell._tc))
                    cells.append(" ".join(cell.text.split()))
                if any(cells):
                    rows.append("| " + " | ".join(cells) + " |")
            if rows:
                yield "t", "\n".join(rows)


class HtmlBlocks(HTMLParser):
    """Paragraph texts and tables of a saved HTML body, in order (what iter_blocks gives for a .docx)."""

    BLOCK = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "main", "br"}
    SKIP = {"script", "style", "svg", "button"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.buf, self.skip = [], [], 0
        self.depth, self.rows, self.cells, self.cell = 0, [], None, None

    def flush(self):
        text = " ".join("".join(self.buf).split())
        self.buf = []
        if text:
            self.blocks.append(("p", text))

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "table":
            if self.depth == 0:
                self.flush()
                self.rows = []
            self.depth += 1
        elif self.depth:
            if tag == "tr":
                self.cells = []
            elif tag in ("td", "th"):
                self.cell = []
            elif tag in ("br", "p") and self.cell is not None:
                self.cell.append(" ")
        elif tag in self.BLOCK:
            self.flush()

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == "table" and self.depth:
            self.depth -= 1
            if self.depth == 0 and self.rows:
                self.blocks.append(("t", "\n".join(self.rows)))
        elif self.depth:
            if tag in ("td", "th") and self.cell is not None and self.cells is not None:
                self.cells.append(" ".join("".join(self.cell).split()))
                self.cell = None
            elif tag == "tr" and self.cells is not None:
                if any(self.cells):
                    self.rows.append("| " + " | ".join(self.cells) + " |")
                self.cells = None
        elif tag in self.BLOCK:
            self.flush()

    def handle_data(self, data):
        if self.skip:
            return
        if self.depth:
            if self.cell is not None:
                self.cell.append(data)
        else:
            self.buf.append(data)


def iter_html_blocks(text):
    parser = HtmlBlocks()
    parser.feed(text)
    parser.close()
    parser.flush()
    return parser.blocks


def split_units(blocks, qcvn):
    """Group blocks into (heading, chapter, lines) units: one per article/section/annex."""
    units, chapter, cur = [], "", None
    pending_chapter = False
    for kind, text in blocks:
        if kind == "p":
            if RE_CHAPTER.match(text):
                chapter, pending_chapter = text, True
                continue
            if pending_chapter and not RE_ARTICLE.match(text) and not RE_SECTION.match(text):
                chapter, pending_chapter = f"{chapter}. {text}", False  # chapter title line
                continue
            pending_chapter = False
            starts = (
                RE_ARTICLE.match(text)
                or RE_ANNEX.match(text)
                or RE_SECTION.match(text)
                or (qcvn and (RE_QCVN_L1.match(text) or RE_QCVN_L2.match(text)) and len(text) < 150)
            )
            if starts:
                if RE_ANNEX.match(text):
                    chapter = ""
                cur = {"heading": text, "chapter": chapter, "lines": [text]}
                units.append(cur)
                continue
        if cur is None:  # preamble before the first article
            cur = {"heading": "Phần mở đầu", "chapter": "", "lines": []}
            units.append(cur)
        cur["lines"].append(text)
    return units


def keep_unit(heading, articles):
    """True for the preamble and for the listed articles."""
    if heading == "Phần mở đầu":
        return True
    m = RE_ARTICLE_NUMBER.match(heading)
    return bool(m) and int(m.group(1)) in articles


def pack(unit, header):
    """Split a unit into parent chunks of at most MAX_CHARS, repeating the header."""
    ctx = header + (f"\n{unit['chapter']}" if unit["chapter"] else "")
    chunks, buf = [], []
    for line in unit["lines"]:
        for piece in [line[i : i + MAX_CHARS] for i in range(0, len(line), MAX_CHARS)]:
            if buf and sum(len(x) + 1 for x in buf) + len(piece) > MAX_CHARS:
                chunks.append(buf)
                buf = [f"{unit['heading'][:200]} (tiếp theo)"]
            buf.append(piece)
    if buf:
        chunks.append(buf)
    return [ctx + "\n" + "\n".join(c) for c in chunks]


def main(src_dir, out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for path in sorted([*Path(src_dir).glob("*.docx"), *Path(src_dir).glob("*.html")]):
        key = next((k for k in DOCS if path.name.startswith(k)), None)
        if key is None:
            print(f"skip {path.name} (not in DOCS: superseded or unknown)")
            continue
        citation, title, note = DOCS[key]
        header = f"[{citation} — {title} — {note}]"
        if path.suffix == ".html":
            blocks = iter_html_blocks(path.read_text(encoding="utf-8"))
        else:
            blocks = iter_blocks(docx.Document(str(path)))
        units = split_units(blocks, qcvn=key.startswith("107_"))
        if key in ONLY_ARTICLES:
            units = [u for u in units if keep_unit(u["heading"], ONLY_ARTICLES[key])]
        parents = [c for u in units for c in pack(u, header)]
        target = out / f"{key}.txt"
        target.write_text(SEPARATOR.join(parents) + "\n", encoding="utf-8")
        sizes = [len(p) for p in parents]
        print(f"{target.name}: {len(units)} units, {len(parents)} parents, max {max(sizes)} chars")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
