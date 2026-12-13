import difflib
import json
import unicodedata

MAX_EVIDENCE = 8
FUZZY_MIN = 0.88


def norm(s):
    s = unicodedata.normalize("NFC", s or "")
    s = s.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'").replace(" ", " ")
    return re.sub(r"\s+", " ", s).strip()


def loose(s):
    return re.sub(r"[^\w]+", " ", norm(s).lower()).strip()


def parse_quotes(text):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            data = json.loads(text[start:end + 1])
            items = data.get("trich_dan") or data.get("quotes") or []
            return [i for i in items if isinstance(i, dict)]
        except ValueError:
            pass
    out = []
    for m in re.finditer(r'"doan"\s*:\s*(\d+)\s*,\s*"nguyen_van"\s*:\s*"((?:[^"\\]|\\.)*)"', text):
        out.append({"doan": int(m.group(1)), "nguyen_van": json.loads('"' + m.group(2) + '"')})
    return out


def coverage(q, line):
    """Share of the quote found in order inside one compact stretch of the line (0..1)."""
    if not line or len(line) < 0.5 * len(q):
        return 0.0
    anchor = difflib.SequenceMatcher(None, line, q, autojunk=False).find_longest_match(0, len(line), 0, len(q))
    if anchor.size < 8:
        return 0.0
    start = max(0, anchor.a - anchor.b - 5)
    window = line[start:start + int(len(q) * 1.15) + 10]
    blocks = difflib.SequenceMatcher(None, window, q, autojunk=False).get_matching_blocks()
    return sum(b.size for b in blocks if b.size >= 2) / len(q)


def find_line(block_lines, quote):
    """Return (first, last) line index of the quote inside the block, or None."""
    q = norm(quote).strip(' ."…;')
    if len(q) < 8:
        return None
    joined, starts = "", []
    for ln in block_lines:
        starts.append(len(joined))
        joined += norm(ln) + "\n"
    pos = joined.find(q)
    if pos < 0:
        lq = loose(q)
        for i, ln in enumerate(block_lines):
            if lq and lq in loose(ln):
                return i, i
        best, best_i = 0.0, None
        for i, ln in enumerate(block_lines):
            r = coverage(q, norm(ln))
            if r > best:
                best, best_i = r, i
        return (best_i, best_i) if best >= FUZZY_MIN else None
    first = max(i for i, s in enumerate(starts) if s <= pos)
    last = max(i for i, s in enumerate(starts) if s <= pos + len(q) - 1)
    return first, last


def exact_line(block_lines, quote):
    """(first, last) when the quote is in the block word for word, else None (no fuzzy match)."""
    q = norm(quote).strip(' ."…;')
    if len(q) < 8:
        return None
    joined, starts = "", []
    for ln in block_lines:
        starts.append(len(joined))
        joined += norm(ln) + "\n"
    pos = joined.find(q)
    if pos < 0:
        return None
    first = max(i for i, s in enumerate(starts) if s <= pos)
    last = max(i for i, s in enumerate(starts) if s <= pos + len(q) - 1)
    return first, last


def is_table(ln):
    return ln.lstrip().startswith("|")


def expand(lines, first, last):
    """Grow a match to whole units: table header rows, the clause line before a lettered point,
    and the lettered points that follow a line ending with ':'."""
    keep = list(range(first, last + 1))
    if is_table(lines[first]):
        top = first
        while top > 0 and is_table(lines[top - 1]):
            top -= 1
        keep = sorted(set(list(range(top, min(top + 3, first))) + keep))
    if re.match(r"^[a-zđ]\)\s", lines[first].lstrip("“\"")):
        for j in range(first - 1, -1, -1):
            if re.match(r"^[“\"]?\d+\.\s", lines[j]) or lines[j].startswith("Điều "):
                if lines[j].rstrip().endswith(":") or len(lines[j]) <= 220:
                    keep.insert(0, j)
                break
    if lines[last].rstrip().endswith(":"):
        j = last + 1
        while j < len(lines) and len(keep) < 14 and re.match(r"^([a-zđ]\)|-|\+)\s", lines[j].lstrip("“\"")):
            keep.append(j)
            j += 1
    return sorted(set(keep))


def amends(block, dieu):
    """True when article `dieu` of the block's document is one that amends another document."""
    so = block["so_hieu"]
    return so in AMENDING and dieu in AMENDING[so][2]


def new_wording_position(block, info, lines, idx, at):
    """Where line idx sits in the law it amends, when the amending line at `at` replaces a whole article or whole
    khoản and the line is part of the new wording: {doc, dieu, khoan, diem, title}, else None. The khoản is the
    new wording's own numbering, the điểm only that of the quoted line, the title that of a new whole article."""
    i = amendment_of_line(block["so_hieu"], info["dieu"], info["khoan"], info["diem"])
    if i is None or idx <= at:
        return None
    a = AMENDMENTS[i]
    if a[2] is not None and not (a[2] and all(points is None for points in a[2].values())):
        return None  # a single point is named in full by the amending line itself
    m = re.match(r"^[“\"]?([a-zđ])\)\s", lines[idx])
    pos = {"doc": a[0], "dieu": a[1], "khoan": None, "diem": m.group(1) if m else None, "title": ""}
    for j in range(idx, at, -1):
        m = re.match(r"^[“\"]Điều (\d+)\.\s*(.*)", lines[j])
        if m:
            pos["title"] = m.group(2).rstrip("”\"")
            break
        m = re.match(r"^[“\"]?(\d+)\.\s", lines[j])
        if m and pos["khoan"] is None:
            pos["khoan"] = int(m.group(1))
    if pos["khoan"] is None and a[2] and len(a[2]) == 1:
        pos["khoan"] = next(iter(a[2]))
    return pos


def locate(block, lines, idx):
    """Article/clause/point/section of line idx, read upward through the chunk. Inside an amending article
    the khoản and điểm are those of the amending lines ("3. Sửa đổi, bổ sung ...:"), not of the quoted text;
    `moi` then says where the quoted text sits in the law it amends (see new_wording_position)."""
    info = {"dieu": None, "dieu_title": "", "khoan": None, "diem": None, "muc": None, "sua_doi": None, "moi": None}
    top = -1
    for j in range(idx, -1, -1):
        m = re.match(r"^Điều (\d+)\.\s*(.*)", lines[j])
        if m:
            info["dieu"], info["dieu_title"] = int(m.group(1)), m.group(2).replace(" (tiếp theo)", "")
            top = j
            break
    if amends(block, info["dieu"]):
        point, at = None, None
        for j in range(idx, top, -1):
            m = AMEND_KHOAN.match(lines[j])
            if m:
                info["khoan"], info["sua_doi"], at = int(m.group(1)), m.group(2), j
                if point:
                    info["diem"], info["sua_doi"], at = point[0], complete_wording(point[1], m.group(2)), point[2]
                break
            m = AMEND_DIEM.match(lines[j])
            if m and point is None:
                point = (m.group(1), m.group(2), j)
        if point and info["khoan"] is None:
            i = point_amendment(block["so_hieu"], info["dieu"], point[0], point[1])
            if i is not None:
                a = AMENDMENTS[i]
                info["khoan"], info["diem"], info["sua_doi"], at = a[5], a[6], a[7], point[2]
        if at is None:
            # a long new article is cut off from its amending line ("7. Sửa đổi, bổ sung Điều 21 như sau:"), which
            # stays in the chunk before: its heading names the article, the table the amending line
            for j in range(idx, top, -1):
                m = re.match(r"^[“\"]Điều (\d+)\.", lines[j])
                if m:
                    found = [a for a in AMENDMENTS if a[3] == block["so_hieu"] and a[4] == info["dieu"]
                             and a[1] == int(m.group(1)) and a[2] is None]
                    if len(found) == 1:
                        info["khoan"], info["diem"], info["sua_doi"], at = found[0][5], found[0][6], found[0][7], j - 1
                    break
        if at is not None:
            info["moi"] = new_wording_position(block, info, lines, idx, at)
        return info
    m = re.match(r"^[“\"]?([a-zđ])\)\s", lines[idx])
    if m:
        info["diem"] = m.group(1)
    for j in range(idx, top, -1):
        bare = lines[j].lstrip("“\"")
        m = re.match(r"^(\d+(?:\.\d+)+)\.\s", bare)
        if m and info["muc"] is None:
            info["muc"] = m.group(1)
            continue
        m = re.match(r"^(\d+)\.\s", bare)
        if m and info["khoan"] is None:
            info["khoan"] = int(m.group(1))
            continue
        m = re.match(r"^([a-zđ])\)\s", bare)
        if m and info["diem"] is None and info["khoan"] is None:
            info["diem"] = m.group(1)
    return info


def label(block, info):
    doc, so = block["doc"], block["so_hieu"]
    if "107/2026" in so and info["muc"]:
        return f"mục {info['muc']} QCVN 15:2026/BCA"
    parts = []
    if info["diem"]:
        parts.append(f"điểm {info['diem']}")
    if info["khoan"]:
        parts.append(f"khoản {info['khoan']}")
    if info["dieu"]:
        parts.append(f"Điều {info['dieu']}")
    moi = info.get("moi")
    if moi:
        at = ([f"điểm {moi['diem']}"] if moi["diem"] else []) + ([f"khoản {moi['khoan']}"] if moi["khoan"] else [])
        return " ".join(at + [f"Điều {moi['dieu']}", full_name(moi["doc"])]) + \
            f" (được sửa đổi, bổ sung bởi {' '.join(parts + [doc])})"
    if amends(block, info["dieu"]):
        what = info["sua_doi"] or info["dieu_title"]
        tail = f" ({what} {full_name(AMENDING[so][0])})" if what and "Điều" in what else ""
        return " ".join(parts + [doc]) + tail
    return " ".join(parts + [doc])


def superseded_by(block, info):
    """The latest amendment that replaced the quoted text, or None. For a quote of an amending line, a
    later document that amended the same part again."""
    so, dieu = block["so_hieu"], info["dieu"]
    if dieu is None:
        return None
    if amends(block, dieu):
        i = amendment_of_line(so, dieu, info["khoan"], info["diem"])
        return later_amendment(i) if i is not None else None
    found = None
    for a in AMENDMENTS:
        if a[0] == so and a[1] == dieu and replaces(a[2], info["khoan"], info["diem"]):
            found = a
    return found


def main(llm_text: str, blocks: str) -> dict:
    """Keep only quotes found verbatim (or near-verbatim) in the retrieved chunks, replace them with
    the exact source lines, and attach a citation computed from the chunk structure."""
    blocks = json.loads(blocks or "[]")
    split = {b["n"]: b["text"].split("\n") for b in blocks}
    by_n = {b["n"]: b for b in blocks}
    evidence, seen = [], set()
    for q in parse_quotes(llm_text):
        quote = str(q.get("nguyen_van") or q.get("text") or "")
        try:
            first_try = [int(q.get("doan"))]
        except (TypeError, ValueError):
            first_try = []
        hit = None
        for n in first_try + [b["n"] for b in blocks if b["n"] not in first_try]:
            if n in split:
                span = find_line(split[n], quote)
                if span:
                    hit = (n, span)
                    break
        if not hit:
            continue
        hits = [hit] + [(m, exact_line(split[m], quote)) for m in split if m != hit[0] and exact_line(split[m], quote)]
        for n, (first, last) in hits:
            lines = split[n]
            rows = expand(lines, first, last)
            key = (n, tuple(rows))
            if key in seen:
                continue
            seen.add(key)
            info = locate(by_n[n], lines, first)
            moi = info["moi"]
            title = f"Điều {info['dieu']}. {info['dieu_title']}".strip() if info["dieu"] else ""
            if moi and moi["title"]:
                title = f"Điều {moi['dieu']}. {moi['title']} ({full_name(moi['doc'])}, đã sửa đổi)"
            evidence.append({"n": n, "label": label(by_n[n], info), "text": "\n".join(lines[i] for i in rows),
                             "superseded_by": superseded_by(by_n[n], info), "dieu": info["dieu"],
                             "khoan": info["khoan"], "diem": info["diem"], "title": title,
                             "header": by_n[n].get("header", ""), "doc": by_n[n]["so_hieu"]})
    kept = []
    for e in evidence:
        a = e["superseded_by"]
        if a:
            if any(x["doc"] == a[3] and x["dieu"] == a[4] and (a[5] is None or x["khoan"] == a[5])
                   and (a[6] is None or x["diem"] == a[6]) for x in evidence):
                continue  # the amending text is quoted instead
            verb = "đã bị bãi bỏ bởi" if a[7].startswith("Bãi bỏ") else "đã được sửa đổi bởi"
            e["label"] += f" – {verb} {amendment_ref(a)}"
        kept.append(e)
    kept = kept[:MAX_EVIDENCE]
    def head(i, e):
        extra = [f"Thuộc: {e['title']}"] if e["title"] else []
        extra += [f"Văn bản: {e['header']}"] if e["header"] else []
        return "\n".join([f"[{i}] ({e['label']})", *extra])
    evidence_text = "\n\n".join(f"{head(i, e)}\n{e['text']}" for i, e in enumerate(kept, 1))
    fallback = "Theo các văn bản hiện hành:\n\n" + "\n\n".join(
        f"- {e['text'].strip()} ({e['label']})" for e in kept)
    labels = json.dumps([e["label"] for e in kept], ensure_ascii=False)
    return {"evidence": evidence_text, "fallback": fallback, "count": len(kept), "labels": labels}
