"""Checks of the procedure chatflow's code nodes against the tables and the documents in ../kb-docs, without HCC or a
model.

usage: python test-procedure-nodes.py      (PyYAML needed; prints one line per check, exits 1 when one fails)

For every procedure and every combination of form options: the answer renders, holds the lines its table gives
for those options and no other, is the same every time, ends with the draft note, the unit's details and the
portal button. Every article and clause a line cites exists in the cited document, and every number a line states
is written in one of the documents it cites.
"""

import importlib.util
import itertools
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
KB = HERE.parent / "kb-docs"
FAILED = []

spec = importlib.util.spec_from_file_location("builder", HERE / "build-procedure-chatflow.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def check(name, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


def namespace(code):
    ns = {}
    exec(compile(code, "node", "exec"), ns)
    return ns


DOC = re.compile(r"(\d+/\d{4}/(?:TT-BCA|TT-BTC|TT-BXD|QH15|NĐ-CP))")


def kb_text(number):
    path = KB / (number.replace("/", "_").replace("NĐ", "ND") + ".txt")
    return path.read_text(encoding="utf-8").replace("\n§§§\n", "\n") if path.exists() else None


def article(text, n):
    """The text of article n (all its chunks), or None."""
    parts = re.findall(rf"(?ms)^Điều {n}\.[^\n]*\n(.*?)(?=^Điều \d+\.|\Z)", text)
    return "\n".join(parts) if parts else None


def cited(can_cu):
    """(document, article, clauses) for each "khoản a, khoản b Điều N ... <document>" in a citation; an article
    belongs to the first document named after it."""
    out = []
    for segment in re.split(r";", can_cu):
        docs = [(m.start(), m.group(1)) for m in DOC.finditer(segment)]
        for m in re.finditer(r"((?:(?:điểm [a-zđ]+(?:, điểm [a-zđ]+| và điểm [a-zđ]+)* )?khoản \d+(?:, khoản \d+| và "
                             r"khoản \d+)* )?)Điều (\d+)", segment, re.IGNORECASE):
            doc = next((d for pos, d in docs if pos > m.start()), None)
            clauses = [int(k) for k in re.findall(r"khoản (\d+)", m.group(1))]
            out.append((doc, int(m.group(2)), clauses))
    return out


units = builder.unit()
for proc in builder.procedures():
    name = proc["ma"]
    node = namespace(builder.lookup_code(proc, units))
    ns = {**node, "main": lambda node_main=node["main"], **answers: node_main(**answers)["answer"]}
    questions = proc["form"]["cau_hoi"]
    combos = list(itertools.product(*[q["lua_chon"] for q in questions]))
    picked_codes = [{q["ma"]: o["ma"] for q, o in zip(questions, combo, strict=True)} for combo in combos]

    # 1. every combination renders the lines of its table, and only those
    all_ok, wrong = True, []
    for combo, codes in zip(combos, picked_codes, strict=True):
        labels = {q["ma"]: o["nhan"] for q, o in zip(questions, combo, strict=True)}
        answer = ns["main"](**labels)
        again = ns["main"](**labels)
        expected = [r for s in proc["tra_loi"] for r in s["dong"] if ns["applies"](r.get("khi"), codes)]
        others = [r for s in proc["tra_loi"] for r in s["dong"] if not ns["applies"](r.get("khi"), codes)]
        missing = [r["noi_dung"][:50] for r in expected if r["noi_dung"].strip() not in answer]
        extra = [r["noi_dung"][:50] for r in others
                 if r["noi_dung"].strip() not in [e["noi_dung"].strip() for e in expected] and r["noi_dung"].strip() in answer]
        links = [link["url"] for link in proc["lien_ket"] if ns["applies"](link.get("khi"), codes)]
        tail_ok = (all(note in answer for note in proc["luu_y"]) and units["ten"] in answer
                   and all(f'data-link="{u}"' in answer for u in links)
                   and answer.count("data-link=") == len(links))
        if missing or extra or answer != again or not tail_ok:
            all_ok = False
            wrong.append((codes, missing[:2], extra[:2], answer == again, tail_ok))
    check(f"{name}: {len(combos)} combinations render their own lines, draft note, unit and portal buttons", all_ok,
          str(wrong[:2]))
    check(f"{name}: options given by code render the same", ns["main"](**picked_codes[0]) ==
          ns["main"](**{q["ma"]: o["nhan"] for q, o in zip(questions, combos[0], strict=True)}))
    missing_answer = ns["main"](**{questions[0]["ma"]: "", **{q["ma"]: q["lua_chon"][0]["nhan"] for q in questions[1:]}})
    check(f"{name}: a question left empty asks to pick again", "Chọn lại" in missing_answer
          and f'data-message="{proc["cau_menu"]}"' in missing_answer, missing_answer[:200])

    # 2. citations and numbers against the documents
    for section in proc["tra_loi"]:
        for row in section["dong"]:
            if not row.get("can_cu"):
                continue
            label = f"{name}: «{row['noi_dung'][:45].strip()}…»"
            problems, texts = [], []
            for doc, art, clauses in cited(row["can_cu"]):
                text = kb_text(doc) if doc else None
                if text is None:
                    problems.append(f"Điều {art}: document {doc} not in the knowledge base")
                    continue
                texts.append(text)
                body = article(text, art)
                if body is None:
                    problems.append(f"Điều {art} not in {doc}")
                    continue
                # "4.Trị giá ..." in Thông tư 155/2025: a khoản number may lack the space after its dot
                problems += [f"khoản {k} Điều {art} not in {doc}" for k in clauses
                             if not re.search(rf"(?m)^[“\"]?{k}\.(?: |(?=[^\d\s]))", body)]
            check(f"{label} cites existing articles and clauses", not problems, "; ".join(problems))
            numbers = re.findall(r"\d+(?:[./]\d+)*", row["noi_dung"])
            absent = [n for n in numbers if not any(n in t for t in texts)]
            check(f"{label} states only numbers of its documents", not absent, str(absent))

# 3. the menu button match and the label reader
procs = builder.procedures()
quick = namespace(builder.quick_match_code(procs))
for proc in procs:
    menu = proc["cau_menu"]
    check(f"quick match: «{menu}» and its variants", all(quick["main"](q)["thu_tuc"] == proc["ma"] for q in
                                                          (menu, menu.upper(), f"  {menu}. ", f"{menu}?")))
check("quick match: other questions go on to the model", quick["main"]("Tôi mua xe máy cũ, sang tên thế nào?")["thu_tuc"] == "")
pick = namespace(builder.pick_code(procs))
check("pick: a procedure label", pick["main"](f" {procs[0]['ma']}\n")["thu_tuc"] == procs[0]["ma"])
check("pick: khac and unknown text", pick["main"]("khac")["thu_tuc"] == "khac" and pick["main"]("")["thu_tuc"] == "khac"
      and pick["main"](None)["thu_tuc"] == "khac")

print(f"{len(FAILED)} check(s) failed" if FAILED else "all checks passed")
sys.exit(1 if FAILED else 0)
