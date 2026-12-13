"""Write the HCC knowledge base as one printable HTML document per legal text, for PageIndex.

The documents, the articles kept and the validity notes come from ../scripts/build-kb-docs.py, so
PageIndex reads the same text that HCC's knowledge base holds. Each document is laid out the way an
official text is printed (chapter titles centred, article titles bold, tables as tables); the
validity note that HCC puts at the top of every chunk becomes the running header of every page.
render-pdfs.mjs then prints the HTML to PDF.

usage: py312/bin/python -I build-pdfs.py <out_dir>
"""

import html
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HCC = HERE.parents[1]
SOURCES = [HCC / "Docs mẫu", HCC / "Docs đăng ký xe"]

spec = importlib.util.spec_from_file_location("kb", HERE.parent / "scripts" / "build-kb-docs.py")
kb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kb)

CSS = """
@page { size: A4; margin: 24mm 18mm 18mm 22mm; }
body { font-family: "Times New Roman", Times, serif; font-size: 13pt; line-height: 1.38; color: #000; }
p { margin: 0 0 6pt; text-align: justify; }
h1 { font-size: 15pt; text-align: center; margin: 14pt 0 10pt; }
h2 { font-size: 13.5pt; text-align: center; margin: 16pt 0 8pt; }
h3 { font-size: 13pt; margin: 10pt 0 5pt; }
table { border-collapse: collapse; width: 100%; margin: 4pt 0 10pt; font-size: 11pt; }
td { border: 0.6pt solid #444; padding: 2pt 4pt; vertical-align: top; }
"""


def sources():
    for src in SOURCES:
        yield from sorted([*src.glob("*.docx"), *src.glob("*.html")])


def blocks_of(path):
    if path.suffix == ".html":
        return kb.iter_html_blocks(path.read_text(encoding="utf-8"))
    return kb.iter_blocks(kb.docx.Document(str(path)))


def table(text):
    rows = []
    for line in text.split("\n"):
        cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
        rows.append("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in cells) + "</tr>")
    return "<table>" + "".join(rows) + "</table>"


def body(units):
    out, chapter = [], ""
    for unit in units:
        if unit["chapter"] and unit["chapter"] != chapter:
            out.append(f"<h2>{html.escape(unit['chapter'])}</h2>")
        chapter = unit["chapter"]
        for i, line in enumerate(unit["lines"]):
            if line.startswith("| "):
                out.append(table(line))
            elif i == 0 and unit["heading"] == line:
                tag = "h1" if kb.RE_ANNEX.match(line) else ("h2" if kb.RE_SECTION.match(line) else "h3")
                out.append(f"<{tag}>{html.escape(line)}</{tag}>")
            else:
                out.append(f"<p>{html.escape(line)}</p>")
    return "\n".join(out)


def main(out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    manifest = []
    for path in sources():
        key = next((k for k in kb.DOCS if path.name.startswith(k)), None)
        if key is None:
            print(f"skip {path.name} (not in the HCC knowledge base)")
            continue
        citation, title, note = kb.DOCS[key]
        units = kb.split_units(blocks_of(path), qcvn=key.startswith("107_"))
        if key in kb.ONLY_ARTICLES:
            units = [u for u in units if kb.keep_unit(u["heading"], kb.ONLY_ARTICLES[key])]
        page = (f"<!DOCTYPE html><html lang='vi'><head><meta charset='utf-8'><title>{html.escape(citation)}</title>"
                f"<style>{CSS}</style></head><body>\n{body(units)}\n</body></html>")
        target = out / f"{key}.html"
        target.write_text(page, encoding="utf-8")
        manifest.append({"key": key, "html": str(target), "pdf": str(out / f"{key}.pdf"),
                         "header": f"[{citation} — {title} — {note}]", "source": str(path)})
        print(f"{key}: {len(units)} units from {path.name}")
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(manifest)} documents")


if __name__ == "__main__":
    main(sys.argv[1])
