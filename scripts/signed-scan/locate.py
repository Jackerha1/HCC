"""Find on the signed scan every place where the text source and a second source of the same act differ.

Local and read-only. apps.legal runs the self-checks of the bundle (manifest.json) and gives the source diff
table: per article and annex, the words that differ with five words of context. For each row this script finds
the OCR lines of the signed scan (ocr.js output) that best match the context, so montage.js can cut the band out
and a person can read which source the signed text agrees with.

Run from HCC-BE:
  PYTHONPATH=. HCC_ENV_FILE=local-dev.vars DJANGO_SETTINGS_MODULE=config.test_settings \
    uv run python ../HCC/scripts/signed-scan/locate.py --manifest <manifest.json> --ocr <ocr.json> [--ocr ...] \
    --out <rows.json> [--compare <name part>] [--units D] [--items <items-prefix>]
--units D keeps the articles only (a scan without annexes); --units PL the annexes only.
"""

import argparse
import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path


def plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[“”„‟″\"'‘’]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def load_lines(paths: list[str]) -> list[tuple[int, dict]]:
    pages: dict[int, list[dict]] = {}
    for path in paths:
        for page in json.loads(Path(path).read_text(encoding="utf-8")):
            pages[page["page"]] = sorted(page["lines"], key=lambda line: (round(line["top"], 3), line["x"]))
    return [(number, line) for number in sorted(pages) for line in pages[number]]


def article_spans(plains: list[str]) -> dict[str, tuple[int, int]]:
    """Line range of every article on the scan, from its heading to the next article's heading."""
    starts: list[tuple[int, int]] = []
    for i, text in enumerate(plains):
        m = re.match(r"dieu (\d+)[.,:]? ", text + " ")
        if m and int(m.group(1)) == (starts[-1][0] + 1 if starts else 1):
            starts.append((int(m.group(1)), i))
    ends = [i for _, i in starts[1:]] + [len(plains)]
    return {f"D{n}": (i, end) for (n, i), end in zip(starts, ends, strict=True)}


def best_window(flat: list[tuple[int, dict]], plains: list[str], context: str, core: str, lo: int, hi: int) -> tuple[float, int, int]:
    best = (-1.0, lo, lo + 1)
    for i in range(lo, hi):
        for size in (1, 2, 3):
            j = i + size
            if j > hi or flat[j - 1][0] != flat[i][0]:
                break
            window = " ".join(plains[i:j])
            sm = difflib.SequenceMatcher(None, context, window, autojunk=False)
            covered = sum(block.size for block in sm.get_matching_blocks()) / max(1, len(context))
            score = covered - 0.02 * size + (0.05 if core and core in window else 0.0)
            if score > best[0]:
                best = (score, i, j)
    return best


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--ocr", required=True, action="append")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--compare", default="", help="only the compare file whose name contains this")
    ap.add_argument("--units", default="", help="D (articles) or PL (annexes); empty keeps both")
    ap.add_argument("--items")
    ap.add_argument("--per", type=int, default=6)
    args = ap.parse_args()

    import django

    django.setup()
    from apps.legal import checks

    report = checks.run(args.manifest)
    flat = load_lines(args.ocr)
    plains = [plain(line["t"]) for _, line in flat]
    spans = article_spans(plains)
    rows = []
    for table in report.source_diff:
        if args.compare not in table.name or table.error:
            continue
        for row in table.rows:
            if args.units and not re.fullmatch(rf"{args.units}\d+[a-z]?", row.unit):
                continue
            context = plain(" ".join(x for x in (row.before, row.ours or row.theirs, row.after) if x))
            core = plain(row.ours or row.theirs)
            lo, hi = spans.get(row.unit, (0, len(flat)))
            score, i, j = best_window(flat, plains, context, core, lo, hi)
            page = flat[i][0]
            lines = [line for _, line in flat[i:j]]
            rows.append(
                {
                    "n": len(rows) + 1,
                    "compare": table.name,
                    "unit": row.unit,
                    "location": row.location,
                    "ours": row.ours,
                    "theirs": row.theirs,
                    "before": row.before,
                    "after": row.after,
                    "page": page,
                    "top": round(max(0.0, min(line["top"] for line in lines) - 0.012), 4),
                    "bottom": round(min(1.0, max(line["bottom"] for line in lines) + 0.012), 4),
                    "score": round(score, 2),
                    "ocr": " / ".join(line["t"] for line in lines),
                }
            )
    args.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{report.bundle.doc_number if report.bundle else args.manifest}: rows located {len(rows)}")
    for r in rows:
        where = r["location"].split("#", 1)[-1]
        print(f"  #{r['n']:<3} p{r['page']:<3} score {r['score']:.2f} {where} «{r['ours']}» / «{r['theirs']}» | {r['ocr'][:70]}")
    if args.items:
        for k in range(0, len(rows), args.per):
            items = [
                {
                    "page": r["page"],
                    "top": r["top"],
                    "bottom": r["bottom"],
                    "label": f"#{r['n']} trang {r['page']} {r['location'].split('#', 1)[-1]} · nguồn chữ «{r['ours']}»"
                    f" · nguồn so «{r['theirs']}»",
                }
                for r in rows[k : k + args.per]
            ]
            Path(f"{args.items}-{k // args.per + 1}.json").write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
