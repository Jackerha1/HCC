# Shared by several code nodes; the builder prepends this file to each node that uses it.
import re


def so_hieu(name):
    """The document number at the start of a document name, e.g. 17/2026/TT-BXD (the name of
    Thông tư 17/2026 also mentions 14/2025, so a plain substring test is not enough)."""
    m = re.search(r"\d+/\d{4}/[A-ZĐ0-9-]+", name or "")
    return m.group(0) if m else ""


def full_name(number):
    """'Thông tư 79/2024/TT-BCA' or 'Luật 36/2024/QH15' from a document number."""
    kind = "Luật" if "/QH" in number else "Nghị định" if "NĐ-CP" in number else "Thông tư"
    return f"{kind} {number}"


# Amending document -> (the document it amends, the date its amendments took effect, its articles that
# amend). Inside those articles each numbered khoản or lettered điểm starting with "Sửa đổi", "Bổ sung",
# "Bãi bỏ"... says what it changes; the text after it, in quotes, is the new wording.
AMENDING = {
    "13/2025/TT-BCA": ("79/2024/TT-BCA", "01/03/2025", {12}),
    "51/2025/TT-BCA": ("79/2024/TT-BCA", "01/07/2025", {1}),
    "62/2026/TT-BCA": ("79/2024/TT-BCA", "18/05/2026", {7}),
    "17/2026/TT-BXD": ("14/2025/TT-BXD", "01/07/2026", set(range(1, 14))),
    "118/2025/QH15": ("36/2024/QH15", "01/07/2026", {7}),
}

# Every amendment, oldest first: (amended document, its article, part replaced, amending document,
# amending article, amending khoản or None, amending điểm or None, wording). The part replaced is
# {khoản: [điểm] or None for the whole khoản}, None for the whole article, or {} when only new text is
# added. The wording is the amending line as written, completed with the article it belongs to; for
# Thông tư 17/2026, which gives each amended article one article of its own, it is that article's title.
# Changes of single phrases ("Bỏ cụm từ", "Thay thế cụm từ") and of forms or appendices are not listed.
AMENDMENTS = [
    ("79/2024/TT-BCA", 3, {8: None}, "13/2025/TT-BCA", 12, 1, None, "Sửa đổi, bổ sung khoản 8 Điều 3"),
    ("79/2024/TT-BCA", 3, {9: None}, "13/2025/TT-BCA", 12, 2, None, "Sửa đổi, bổ sung khoản 9 Điều 3"),
    ("79/2024/TT-BCA", 4, {2: ["b"]}, "13/2025/TT-BCA", 12, 3, None, "Sửa đổi, bổ sung điểm b khoản 2 Điều 4"),
    ("79/2024/TT-BCA", 4, {4: None}, "13/2025/TT-BCA", 12, 4, None, "Sửa đổi, bổ sung khoản 4 Điều 4"),
    ("79/2024/TT-BCA", 4, {5: None}, "13/2025/TT-BCA", 12, 5, None, "Sửa đổi, bổ sung khoản 5 Điều 4"),
    ("79/2024/TT-BCA", 11, {3: ["b"]}, "13/2025/TT-BCA", 12, 6, None, "Sửa đổi, bổ sung điểm b khoản 3 Điều 11"),
    ("79/2024/TT-BCA", 14, {1: ["c"]}, "13/2025/TT-BCA", 12, 7, None, "Sửa đổi, bổ sung điểm c khoản 1 Điều 14"),
    ("79/2024/TT-BCA", 27, {2: ["b"]}, "13/2025/TT-BCA", 12, 8, None, "Sửa đổi, bổ sung điểm b khoản 2 Điều 27"),
    ("79/2024/TT-BCA", 34, {3: None}, "13/2025/TT-BCA", 12, 9, None, "Sửa đổi, bổ sung khoản 3 Điều 34"),
    ("79/2024/TT-BCA", 4, {3: None}, "13/2025/TT-BCA", 12, 11, None, "Bãi bỏ khoản 3 Điều 4"),
    ("79/2024/TT-BCA", 3, {8: None}, "51/2025/TT-BCA", 1, 1, "a", "Sửa đổi, bổ sung khoản 8 Điều 3"),
    ("79/2024/TT-BCA", 3, {9: None}, "51/2025/TT-BCA", 1, 1, "b", "Sửa đổi, bổ sung khoản 9 Điều 3"),
    ("79/2024/TT-BCA", 4, {2: None}, "51/2025/TT-BCA", 1, 2, "a", "Sửa đổi, bổ sung khoản 2 Điều 4"),
    ("79/2024/TT-BCA", 4, {4: None}, "51/2025/TT-BCA", 1, 2, "b", "Sửa đổi, bổ sung khoản 4 Điều 4"),
    ("79/2024/TT-BCA", 4, {5: None}, "51/2025/TT-BCA", 1, 2, "c", "Sửa đổi, bổ sung khoản 5 Điều 4"),
    ("79/2024/TT-BCA", 3, {6: None}, "62/2026/TT-BCA", 7, 1, None, "Sửa đổi, bổ sung khoản 6 Điều 3"),
    ("79/2024/TT-BCA", 7, None, "62/2026/TT-BCA", 7, 2, None, "Sửa đổi, bổ sung Điều 7"),
    ("79/2024/TT-BCA", 14, {1: ["a"]}, "62/2026/TT-BCA", 7, 3, "a", "Sửa đổi, bổ sung điểm a khoản 1 Điều 14"),
    ("79/2024/TT-BCA", 14, {2: ["a"]}, "62/2026/TT-BCA", 7, 3, "b", "Sửa đổi, bổ sung điểm a khoản 2 Điều 14"),
    ("79/2024/TT-BCA", 14, {3: None}, "62/2026/TT-BCA", 7, 3, "c", "Sửa đổi, bổ sung khoản 3 Điều 14"),
    ("79/2024/TT-BCA", 16, {1: None}, "62/2026/TT-BCA", 7, 4, None, "Sửa đổi, bổ sung khoản 1 Điều 16"),
    ("79/2024/TT-BCA", 17, {2: ["c"]}, "62/2026/TT-BCA", 7, 5, None, "Sửa đổi, bổ sung điểm c khoản 2 Điều 17"),
    ("79/2024/TT-BCA", 20, {2: None}, "62/2026/TT-BCA", 7, 6, None, "Sửa đổi, bổ sung khoản 2 Điều 20"),
    ("79/2024/TT-BCA", 21, None, "62/2026/TT-BCA", 7, 7, None, "Sửa đổi, bổ sung Điều 21"),
    ("79/2024/TT-BCA", 26, None, "62/2026/TT-BCA", 7, 8, None, "Sửa đổi, bổ sung Điều 26"),
    ("14/2025/TT-BXD", 5, {1: None, 4: ["a"]}, "17/2026/TT-BXD", 1, None, None,
     "Sửa đổi, bổ sung một số điểm, khoản của Điều 5"),
    ("14/2025/TT-BXD", 6, {1: None, 4: None}, "17/2026/TT-BXD", 2, None, None, "Sửa đổi, bổ sung một số khoản của Điều 6"),
    ("14/2025/TT-BXD", 7, {1: ["c"], 4: None}, "17/2026/TT-BXD", 3, None, None,
     "Sửa đổi, bổ sung một số điểm, khoản của Điều 7"),
    ("14/2025/TT-BXD", 9, {3: None}, "17/2026/TT-BXD", 4, None, None, "Sửa đổi, bổ sung khoản 3 của Điều 9"),
    ("14/2025/TT-BXD", 13, {2: None}, "17/2026/TT-BXD", 5, None, None, "Sửa đổi, bổ sung khoản 2 của Điều 13"),
    ("14/2025/TT-BXD", 14, {2: ["b"]}, "17/2026/TT-BXD", 6, None, None, "Sửa đổi, bổ sung điểm b khoản 2 của Điều 14"),
    ("14/2025/TT-BXD", 22, None, "17/2026/TT-BXD", 7, None, None, "Sửa đổi, bổ sung Điều 22"),
    ("14/2025/TT-BXD", 23, {3: ["a", "c", "d"]}, "17/2026/TT-BXD", 8, None, None,
     "Sửa đổi, bổ sung một số điểm của khoản 3 Điều 23"),
    ("14/2025/TT-BXD", 27, {2: ["b"], 3: None}, "17/2026/TT-BXD", 9, None, None,
     "Sửa đổi, bổ sung một số điểm, khoản của Điều 27"),
    ("14/2025/TT-BXD", 28, {}, "17/2026/TT-BXD", 10, None, None, "Bổ sung điểm d vào khoản 1 Điều 28"),
    ("14/2025/TT-BXD", 29, {3: ["b", "d"]}, "17/2026/TT-BXD", 11, None, None,
     "Sửa đổi, bổ sung một số điểm, khoản của Điều 29"),
    ("14/2025/TT-BXD", 30, {1: ["e", "k", "o"], 2: None}, "17/2026/TT-BXD", 12, None, None,
     "Sửa đổi, bổ sung một số điểm, khoản của Điều 30"),
    ("14/2025/TT-BXD", 31, {2: None}, "17/2026/TT-BXD", 13, None, None, "Sửa đổi, bổ sung khoản 2 của Điều 31"),
    ("36/2024/QH15", 7, {1: ["c", "d"]}, "118/2025/QH15", 7, 1, "a", "Sửa đổi, bổ sung điểm c và điểm d khoản 1 Điều 7"),
    ("36/2024/QH15", 7, {1: ["h"]}, "118/2025/QH15", 7, 1, "b", "Sửa đổi, bổ sung điểm h khoản 1 Điều 7"),
    ("36/2024/QH15", 9, {18: None}, "118/2025/QH15", 7, 2, None,
     "Sửa đổi, bổ sung khoản 18 và bổ sung khoản 18a vào sau khoản 18 Điều 9"),
    ("36/2024/QH15", 10, {3: None}, "118/2025/QH15", 7, 3, None, "Sửa đổi, bổ sung khoản 3 Điều 10"),
    ("36/2024/QH15", 27, {3: ["a", "b"]}, "118/2025/QH15", 7, 4, None, "Sửa đổi, bổ sung điểm a và điểm b khoản 3 Điều 27"),
    ("36/2024/QH15", 34, {4: None}, "118/2025/QH15", 7, 5, "a", "Sửa đổi, bổ sung khoản 4 Điều 34"),
    ("36/2024/QH15", 34, {6: None}, "118/2025/QH15", 7, 5, "b", "Sửa đổi, bổ sung khoản 6 Điều 34"),
    ("36/2024/QH15", 35, {2: None, 3: None}, "118/2025/QH15", 7, 6, None, "Sửa đổi, bổ sung khoản 2 và khoản 3 Điều 35"),
    ("36/2024/QH15", 41, {7: None}, "118/2025/QH15", 7, 7, None, "Sửa đổi, bổ sung khoản 7 Điều 41"),
    ("36/2024/QH15", 42, {4: None}, "118/2025/QH15", 7, 8, "a", "Sửa đổi, bổ sung khoản 4 Điều 42"),
    ("36/2024/QH15", 42, {5: ["e"]}, "118/2025/QH15", 7, 8, "b", "Sửa đổi, bổ sung điểm e khoản 5 Điều 42"),
    ("36/2024/QH15", 43, {1: None}, "118/2025/QH15", 7, 9, None, "Sửa đổi, bổ sung khoản 1 Điều 43"),
    ("36/2024/QH15", 52, {9: None}, "118/2025/QH15", 7, 10, None, "Sửa đổi, bổ sung khoản 9 Điều 52"),
    ("36/2024/QH15", 57, {9: None}, "118/2025/QH15", 7, 11, None, "Sửa đổi, bổ sung khoản 9 Điều 57"),
    ("36/2024/QH15", 60, {3: ["e"]}, "118/2025/QH15", 7, 12, "a", "Sửa đổi, bổ sung điểm e khoản 3 Điều 60"),
    ("36/2024/QH15", 60, {7: None, 8: None}, "118/2025/QH15", 7, 12, "b",
     "Sửa đổi, bổ sung khoản 7, khoản 8 và bổ sung khoản 9 vào sau khoản 8 Điều 60"),
    ("36/2024/QH15", 61, {4: None}, "118/2025/QH15", 7, 13, "a", "Sửa đổi, bổ sung khoản 4 Điều 61"),
    ("36/2024/QH15", 61, {6: None, 7: None}, "118/2025/QH15", 7, 13, "b",
     "Sửa đổi, bổ sung khoản 6, khoản 7 và bổ sung khoản 8 vào sau khoản 7 Điều 61"),
    ("36/2024/QH15", 62, {5: ["b"]}, "118/2025/QH15", 7, 14, "a", "Sửa đổi, bổ sung điểm b khoản 5 Điều 62"),
    ("36/2024/QH15", 62, {6: None}, "118/2025/QH15", 7, 14, "b", "Sửa đổi, bổ sung khoản 6 Điều 62"),
    ("36/2024/QH15", 64, {1: None}, "118/2025/QH15", 7, 15, None, "Sửa đổi, bổ sung khoản 1 Điều 64"),
    ("36/2024/QH15", 67, {3: None}, "118/2025/QH15", 7, 16, None, "Sửa đổi, bổ sung khoản 3 Điều 67"),
    ("36/2024/QH15", 71, None, "118/2025/QH15", 7, 17, None, "Sửa đổi, bổ sung Điều 71"),
    ("36/2024/QH15", 75, {4: ["c"]}, "118/2025/QH15", 7, 18, None, "Sửa đổi, bổ sung điểm c khoản 4 Điều 75"),
    ("36/2024/QH15", 87, {2: None, 3: None}, "118/2025/QH15", 7, 19, None, "Sửa đổi, bổ sung khoản 2 và khoản 3 Điều 87"),
    ("36/2024/QH15", 88, {2: None}, "118/2025/QH15", 7, 20, "a", "Sửa đổi, bổ sung khoản 2 Điều 88"),
    ("36/2024/QH15", 88, {}, "118/2025/QH15", 7, 20, "b", "Bổ sung khoản 2a vào sau khoản 2 Điều 88"),
    ("36/2024/QH15", 62, {7: None}, "118/2025/QH15", 7, 23, None, "Bãi bỏ khoản 7 Điều 62"),
]

AMEND_KHOAN = re.compile(r"^(\d+)\.\s+((?:Sửa đổi|Bổ sung|Bãi bỏ|Thay thế)[^:]*?)(?: như sau)?(?::|\.$)")
AMEND_DIEM = re.compile(r"^([a-zđ])\)\s+((?:Sửa đổi|Bổ sung|Bãi bỏ|Thay thế)[^:]*?)(?: như sau)?(?::|\.$)")


def complete_wording(point, parent):
    """A lettered amending line names only the khoản or điểm ("Sửa đổi, bổ sung điểm a khoản 1"); add
    the article (and khoản) from its numbered line ("... một số điểm, khoản của Điều 14")."""
    if "Điều" in point:
        return point
    m = re.search(r"của ((?:khoản \d+ )?Điều \d+)", parent or "")
    return f"{point} {m.group(1)}" if m else point


def replaces(part, khoan, diem):
    """True when an amendment replacing `part` replaces khoản/điểm of its article (None: not known)."""
    if part is None:
        return True
    if not part:
        return False
    if khoan is None:
        return True
    if khoan not in part:
        return False
    points = part[khoan]
    return points is None or diem is None or diem in points


def covers(later, part):
    """True when a later amendment's part replaces everything an earlier amendment's part replaced."""
    if later is None:
        return True
    if part is None or not later:
        return False
    return all(k in later and (later[k] is None or (part[k] is not None and set(part[k]) <= set(later[k])))
               for k in part)


def later_amendment(index):
    """The latest amendment that replaces again what AMENDMENTS[index] changed, or None."""
    doc, art, part = AMENDMENTS[index][:3]
    found = None
    for a in AMENDMENTS[index + 1:]:
        if a[0] == doc and a[1] == art and covers(a[2], part):
            found = a
    return found


def current_amendments(doc, art):
    """The amendments of an article that no later amendment has replaced."""
    return [a for i, a in enumerate(AMENDMENTS) if a[0] == doc and a[1] == art and later_amendment(i) is None]


def amendment_of_line(doc, art, khoan, diem):
    """Index in AMENDMENTS of the amending khoản/điểm of document `doc`, or None."""
    for i, a in enumerate(AMENDMENTS):
        if a[3] == doc and a[4] == art and a[5] == khoan and (a[6] == diem or a[6] is None):
            return i
    return None


def point_amendment(doc, art, letter, wording):
    """Index of the lettered amending line `letter) wording` of article `art` when its numbered line is not in
    the chunk (a long article is cut into several chunks): the one listed line it can be, or None."""
    found = [i for i, a in enumerate(AMENDMENTS)
             if a[3] == doc and a[4] == art and a[6] == letter and a[7].startswith(wording)]
    return found[0] if len(found) == 1 else None


def amendment_ref(a):
    """'điểm a khoản 3 Điều 7 Thông tư 62/2026/TT-BCA' for an amendment."""
    parts = ([f"điểm {a[6]}"] if a[6] else []) + ([f"khoản {a[5]}"] if a[5] else []) + [f"Điều {a[4]}"]
    return " ".join(parts + [full_name(a[3])])


def amendment_query(a):
    """Words that find the amending text of an amendment in a search limited to amending documents."""
    if a[5] is None:
        return f"Điều {a[4]}. {a[7]}"
    return f"{a[7]} {full_name(a[0])}"


AMENDED_DOCS = {a[0] for a in AMENDMENTS}


def amending_lines(doc, text):
    """Indices in AMENDMENTS of the amending khoản/điểm lines written in a chunk of amending document `doc`."""
    out, art, khoan = [], None, None
    articles = AMENDING[doc][2] if doc in AMENDING else set()
    for ln in (text or "").split("\n"):
        m = re.match(r"^Điều (\d+)\.", ln)
        if m:
            art, khoan = int(m.group(1)), None
            continue
        if art not in articles:
            continue
        m = AMEND_KHOAN.match(ln)
        if m:
            khoan = int(m.group(1))
            i = amendment_of_line(doc, art, khoan, None)
        else:
            m = AMEND_DIEM.match(ln)
            if not m:
                continue
            if khoan is None:
                i = point_amendment(doc, art, m.group(1), m.group(2))
            else:
                i = amendment_of_line(doc, art, khoan, m.group(1))
        if i is not None and i not in out:
            out.append(i)
    return out


def chunk_amendments(doc, text):
    """(amendments of the articles in a chunk, amending lines of the chunk amended again later): for a chunk of
    an amended document, the amendments still in force of each article it holds; for a chunk of an amending
    document, the later amendments that replace what its own lines changed, as (own line, later) pairs."""
    current, again = [], []
    if doc in AMENDED_DOCS:
        for m in re.finditer(r"^Điều (\d+)\.", text or "", re.M):
            current += [a for a in current_amendments(doc, int(m.group(1))) if a not in current]
    if doc in AMENDING:
        for i in amending_lines(doc, text):
            later = later_amendment(i)
            if later is not None:
                again.append((AMENDMENTS[i], later))
    return current, again
