"""Compare every number of a legal act's text source with the OCR of its signed scan, in reading order.

Local and read-only. The text side is the clause tree apps.legal builds from the bundle (manifest.json), from the
first article up to the signature, each paragraph with the number Word draws in front of it. The scan side is the
macOS Vision OCR that ocr.js writes, from the line that opens "Điều 1" up to "Nơi nhận". OCR noise that is
certain is removed before comparing: the ThuVienPhapLuat margin stamp, page numbers at the top or bottom of a page,
and the point letter "l" that OCR reads as the digit "1". Every remaining difference is listed with the band of the
page it sits on, so montage.js can cut it out for a person to read.

Run from HCC-BE:
  PYTHONPATH=. HCC_ENV_FILE=local-dev.vars DJANGO_SETTINGS_MODULE=config.test_settings \
    uv run python ../HCC/scripts/signed-scan/digits.py --manifest <manifest.json> --ocr <ocr.json> [--ocr ...] \
    --out <diffs.json> [--items <items-prefix>]
--items writes <items-prefix>-1.json, -2.json, ... (at most --per bands each) for:
  osascript -l JavaScript montage.js <signed.pdf> <items-prefix>-N.json <out-N.png>
"""

import argparse
import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path

NUMBER = re.compile(r"\d+(?:[.,]\d+)*%?")
# the ThuVienPhapLuat margin stamp, in capitals; "pháp luật" in the text itself must not match
STAMP = re.compile(r"PH[AÁ]P\s*LU[AÂẬ]T|\+84|www\.|TH[UƯ]\s*VI[EÊỆẾ]N")
# a point letter "l" read as the digit one: "1)" opening a line or a quotation, "điểm 1" in a reference
POINT_L = (
    (re.compile(r'(^|["“\s])1\)'), r"\1l)"),
    (re.compile(r"(\bđi[eêềểễếệ]m|\bđi[eêềể]n)\s+1(?=[\s,;.:)]|$)", re.IGNORECASE), r"\1 l"),
)


def plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text).strip()


def numbers(text: str) -> list[str]:
    text = re.sub(r"cm ?[3'³]", "cm", text)  # cubic centimetres: the file's superscript 3, OCR's apostrophe
    return [m.group(0).rstrip(".,") for m in NUMBER.finditer(text)]


def scan_numbers(paths: list[str]) -> tuple[list[tuple[str, int, dict]], dict[int, list[dict]]]:
    pages: dict[int, list[dict]] = {}
    for path in paths:
        for page in json.loads(Path(path).read_text(encoding="utf-8")):
            pages[page["page"]] = sorted(page["lines"], key=lambda line: (round(line["top"], 3), line["x"]))
    out: list[tuple[str, int, dict]] = []
    started = False
    for number in sorted(pages):
        for line in pages[number]:
            text = line["t"]
            key = plain(text)
            if not started:
                if not re.match(r"dieu 1[.,:]? ", key + " "):
                    continue
                started = True
            if key.startswith("noi nhan"):
                return out, pages
            if STAMP.search(text):
                continue
            if re.fullmatch(r"\d{1,4}", re.sub(r"\W", "", text)) and (line["top"] < 0.09 or line["bottom"] > 0.92):
                continue  # the page number, with whatever specks OCR read around it
            text = re.sub(r"\bv1\b", "vi", text)  # "vi vi phạm" read as "v1 v1"
            for pattern, repl in POINT_L:
                text = pattern.sub(repl, text)
            out.extend((n, number, line) for n in numbers(text))
    return out, pages


def text_numbers(manifest: Path) -> tuple[list[tuple[str, str]], str]:
    import django

    django.setup()
    from apps.legal import bundle, tree

    b = bundle.load(manifest)
    t = tree.build(b)
    body = next(f for f in b.files if f.role == "body")
    out: list[tuple[str, str]] = []
    started = False
    for node in t.nodes:
        if node.source != body.name or node.kind in ("signature", "annex"):
            if started and node.kind in ("signature", "annex"):
                break
            continue
        if node.kind == "article":
            started = True
        if not started:
            continue
        for p in node.paragraphs:
            out.extend((n, node.key) for n in numbers(p.display))
    return out, b.doc_number


def band(pages: dict[int, list[dict]], page: int, lines: list[dict]) -> tuple[float, float]:
    top = min(line["top"] for line in lines) - 0.012
    bottom = max(line["bottom"] for line in lines) + 0.012
    return max(0.0, top), min(1.0, bottom)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--ocr", required=True, action="append")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--items")
    ap.add_argument("--per", type=int, default=8)
    args = ap.parse_args()

    scan, pages = scan_numbers(args.ocr)
    ours, doc_number = text_numbers(args.manifest)
    sm = difflib.SequenceMatcher(None, [x[0] for x in ours], [x[0] for x in scan], autojunk=False)
    diffs = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if j2 > j1:
            hits = scan[j1:j2]
            page = hits[0][1]
            lines = [h[2] for h in hits if h[1] == page]
        else:  # the scan lacks numbers the text has: show the lines around the gap
            before = scan[j1 - 1] if j1 > 0 else scan[0]
            after = scan[j1] if j1 < len(scan) else before
            page = before[1]
            lines = [before[2]] + ([after[2]] if after[1] == page else [])
        top, bottom = band(pages, page, lines)
        diffs.append(
            {
                "n": len(diffs) + 1,
                "tag": tag,
                "text": [x[0] for x in ours[i1:i2]],
                "scan": [x[0] for x in scan[j1:j2]],
                "node": ours[i1][1] if i2 > i1 else (ours[i1 - 1][1] if i1 > 0 else ""),
                "before": [x[0] for x in ours[max(0, i1 - 3) : i1]],
                "page": page,
                "top": round(top, 4),
                "bottom": round(bottom, 4),
                "ocr": " / ".join(line["t"] for line in lines),
            }
        )
    report = {"doc_number": doc_number, "text_numbers": len(ours), "scan_numbers": len(scan), "diffs": diffs}
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{doc_number}: numbers in the text {len(ours)}, in the scan {len(scan)}, places that differ {len(diffs)}")
    for d in diffs:
        node = d["node"].split("#", 1)[-1]
        print(f"  #{d['n']:<3} p{d['page']:<3} {d['tag']:<7} text {d['text']} scan {d['scan']} {node} | {d['ocr'][:80]}")
    if args.items:
        for k in range(0, len(diffs), args.per):
            chunk = diffs[k : k + args.per]
            items = [
                {
                    "page": d["page"],
                    "top": d["top"],
                    "bottom": d["bottom"],
                    "label": f"#{d['n']} trang {d['page']} {d['node'].split('#', 1)[-1]} · file «{' '.join(d['text'])}»"
                    f" · OCR «{' '.join(d['scan'])}»",
                }
                for d in chunk
            ]
            Path(f"{args.items}-{k // args.per + 1}.json").write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
