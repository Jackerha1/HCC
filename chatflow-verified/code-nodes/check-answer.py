import json
import re

# "điểm b khoản 1 Điều 7 Thông tư 79/2024/TT-BCA": the điểm and khoản are optional; the document is kept by its
# number and year, the way it is written in the labels and in the answers.
REF = re.compile(r"(?:điểm ([a-zđ])\s+)?(?:khoản (\d+)\s+)?Điều (\d+)\s+(?:của\s+)?"
                 r"(?:Thông tư|Luật|Nghị định|Nghị quyết|Quyết định)(?:\s+số)?\s+(\d+/\d{4})", re.I)


def numbers(text):
    """Every number written in the text, with the spellings that mean the same value."""
    out = set()
    for tok in re.findall(r"\d+(?:[.,]\d+)*", text or ""):
        out.add(tok)
        plain = tok.replace(".", "")
        out.add(plain)
        if plain.isdigit():
            out.add(str(int(plain)))
        if re.fullmatch(r"\d+", tok):
            out.add(str(int(tok)))
    return out


def refs(text):
    """(điểm, khoản, Điều, document) of every article reference written in the text."""
    return [(m.group(1), m.group(2), m.group(3), m.group(4)) for m in REF.finditer(text or "")]


def citations(answer):
    """The sources the answer gives in brackets after each point, "(điểm b khoản 1 Điều 7 Thông tư ...", as refs. An
    article named in the running text ("theo quy định tại khoản 2 Điều 16 ...") is part of what a quote says, and the
    words after a nested bracket ("(Sửa đổi, bổ sung ...)", "(được sửa đổi, bổ sung bởi ...)") only qualify the source."""
    out = []
    for m in re.finditer(r"\((?=\s*(?:điểm|khoản|Điều) )([^()]*)", answer or "", re.I):
        found = REF.search(m.group(1))
        if found:
            out.append((found.group(1), found.group(2), found.group(3), found.group(4)))
    return out


def wrong_citations(answer, cited, question):
    """Sources in the answer that no verified citation backs: an article of a document no quote comes from, or a
    khoản or điểm other than the one of every quote from that article (a quote whose citation names no khoản or
    điểm backs any)."""
    known = [r for text in [*cited, question] for r in refs(text)]
    wrong = []
    for diem, khoan, dieu, doc in citations(answer):
        same = [k for k in known if k[2] == dieu and k[3] == doc]
        if not any((khoan is None or k[1] is None or k[1] == khoan) and (diem is None or k[0] is None or k[0] == diem)
                   for k in same):
            wrong.append(" ".join(([f"điểm {diem}"] if diem else []) + ([f"khoản {khoan}"] if khoan else [])
                                  + [f"Điều {dieu}", doc]))
    return list(dict.fromkeys(wrong))


def main(answer: str, evidence: str, question: str, fallback: str, labels: str) -> dict:
    """Accept the drafted answer only if every number in it appears in the verified quotes, their citations or the
    question, and every source it gives is the article, khoản and điểm of a verified quote; otherwise answer with
    the quotes themselves."""
    body = re.sub(r"(?m)^\s*(?:[-*•+]|\d+[.)])\s+", "", answer or "")
    allowed = numbers(evidence) | numbers(question) | numbers(labels)
    unknown = sorted(n for n in set(re.findall(r"\d+(?:[.,]\d+)*", body)) if not (numbers(n) & allowed))
    cited = json.loads(labels or "[]")
    wrong = wrong_citations(answer, cited, question)
    if not (answer or "").strip() or unknown or wrong:
        return {"final": fallback, "used_fallback": 1, "unknown_numbers": ", ".join(unknown),
                "wrong_citations": "; ".join(wrong)}
    final = answer.strip()
    if cited and not re.search(r"Điều \d+|mục \d", final):
        final += "\n\nNguồn: " + "; ".join(dict.fromkeys(cited)) + "."
    return {"final": final, "used_fallback": 0, "unknown_numbers": "", "wrong_citations": ""}
