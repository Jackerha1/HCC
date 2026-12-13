"""Checks of the chatflow's code nodes against the documents in HCC/HCC/kb-docs, without HCC or a model.

usage: python3 -I test-code-nodes.py      (prints one line per check, exits 1 when one fails)

The amendment table in code-nodes/shared-amendments.py must match the amending lines as written in the
amending documents, and a quote of amended text must be replaced by the amending text or labelled.
"""

import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
KB = HERE.parent / "kb-docs"
FAILED = []


def node(name):
    """The namespace of a code node as the builder deploys it (shared table first)."""
    src = (HERE / "code-nodes" / "shared-amendments.py").read_text(encoding="utf-8") + "\n\n"
    src += (HERE / "code-nodes" / name).read_text(encoding="utf-8")
    ns = {}
    exec(compile(src, name, "exec"), ns)
    return ns


def check(name, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


SHARED, PLAN, PREPARE, VERIFY = (node(n) for n in
                                 ("shared-amendments.py", "plan-amendments.py", "prepare-context.py", "verify-quotes.py"))
full_name = SHARED["full_name"]


def chunks(number):
    return (KB / (number.replace("/", "_").replace("NĐ", "ND") + ".txt")).read_text(encoding="utf-8").split("\n§§§\n")


def item(number, text, i=0):
    return {"content": text, "metadata": {"document_name": f"{full_name(number)} - văn bản", "segment_id": f"{number}#{i}"}}


def chunk_with(number, needle):
    for i, c in enumerate(chunks(number)):
        if needle in c:
            return item(number, c, i)
    raise AssertionError(f"{needle!r} not in {number}")


def blocks_of(*items):
    out = PREPARE["main"](list(items), [], 0)
    return out, json.loads(out["blocks"])


def quote(blocks, number, needle):
    """A model answer quoting the first line of block `number` that holds `needle`."""
    for b in blocks:
        if b["so_hieu"] == number:
            for ln in b["text"].split("\n"):
                if needle in ln:
                    return {"doan": b["n"], "nguyen_van": ln.strip("“\"”. ")}
    raise AssertionError(f"{needle!r} not in the blocks of {number}")


def verify(blocks, *quotes):
    return VERIFY["main"](json.dumps({"trich_dan": list(quotes)}, ensure_ascii=False), json.dumps(blocks, ensure_ascii=False))


# 1. The table matches the documents: every amending line of an amending article is listed with its
#    khoản, điểm and wording, except changes of phrases, forms and appendices.
AMENDING, AMENDMENTS = SHARED["AMENDING"], SHARED["AMENDMENTS"]
SKIP = re.compile(r"^(Bỏ cụm từ|Bỏ một số cụm từ|Thay thế cụm từ|Thay thế các mẫu|Thay thế Phụ lục)")
for number, (_, _, articles) in AMENDING.items():
    found = set()
    for i, c in enumerate(chunks(number)):
        lines = c.split("\n")[1:]
        block = {"so_hieu": number}
        for idx, ln in enumerate(lines):
            if SHARED["AMEND_KHOAN"].match(ln) or SHARED["AMEND_DIEM"].match(ln):
                info = VERIFY["locate"](block, lines, idx)
                if info["dieu"] in articles and info["sua_doi"]:
                    found.add((info["dieu"], info["khoan"], info["diem"], info["sua_doi"]))
    listed = {(a[4], a[5], a[6], a[7]) for a in AMENDMENTS if a[3] == number and a[5] is not None}
    parents = {(d, k, None) for d, k, p, _ in listed if p}  # numbered lines whose lettered lines are listed
    missing = sorted(x for x in found - listed if not SKIP.match(x[3]) and x[:3] not in parents)
    unknown = sorted(listed - found)
    if listed:  # Thông tư 17/2026 is listed by article, checked by its titles below
        check(f"{number}: amending lines all listed", not missing, str(missing[:3]))
    check(f"{number}: listed lines all written so", not unknown, str(unknown[:3]))
    for a in (a for a in AMENDMENTS if a[3] == number and a[5] is None):
        text = "\n".join(chunks(number))
        check(f"{number}: Điều {a[4]} title", f"\nĐiều {a[4]}. {a[7]}\n" in text)

# 2. Superseded parts: the latest amendment wins; an amending line amended again points to the later one.
ref = SHARED["amendment_ref"]
sup = VERIFY["superseded_by"]
check("79/2024 Điều 7 -> khoản 2 Điều 7 TT 62/2026",
      ref(sup({"so_hieu": "79/2024/TT-BCA"}, {"dieu": 7, "khoan": 1, "diem": "b"})) == "khoản 2 Điều 7 Thông tư 62/2026/TT-BCA")
check("79/2024 khoản 9 Điều 3 -> TT 51/2025 (not TT 13/2025)",
      ref(sup({"so_hieu": "79/2024/TT-BCA"}, {"dieu": 3, "khoan": 9, "diem": None})) == "điểm b khoản 1 Điều 1 Thông tư 51/2025/TT-BCA")
check("79/2024 khoản 1 Điều 3 is in force", sup({"so_hieu": "79/2024/TT-BCA"}, {"dieu": 3, "khoan": 1, "diem": None}) is None)
check("13/2025 khoản 2 Điều 12 amended again by TT 51/2025",
      ref(sup({"so_hieu": "13/2025/TT-BCA"}, {"dieu": 12, "khoan": 2, "diem": None})) == "điểm b khoản 1 Điều 1 Thông tư 51/2025/TT-BCA")
check("13/2025 khoản 7 Điều 12 is in force", sup({"so_hieu": "13/2025/TT-BCA"}, {"dieu": 12, "khoan": 7, "diem": None}) is None)
check("14/2025 Điều 28 only gains a point", sup({"so_hieu": "14/2025/TT-BXD"}, {"dieu": 28, "khoan": 1, "diem": "a"}) is None)

# 3. The second search: its query names the amending lines; Thông tư 17/2026 keeps its former wording.
q = PLAN["main"]([chunk_with("79/2024/TT-BCA", "Điều 7. Thời hạn giải quyết")], "Cấp lại đăng ký xe mất bao lâu?")
check("plan: 79/2024 Điều 7 asks for TT 62/2026", q["need_amend"] == 1
      and "Sửa đổi, bổ sung Điều 7 Thông tư 79/2024/TT-BCA" in q["amend_query"], q["amend_query"])
q = PLAN["main"]([chunk_with("14/2025/TT-BXD", "\nĐiều 9.")], "Tài liệu học lái xe mô tô?")
check("plan: 14/2025 Điều 9 query as before", q["amend_query"].endswith("(Điều 4. Sửa đổi, bổ sung khoản 3 của Điều 9)"),
      q["amend_query"])
q = PLAN["main"]([chunk_with("13/2025/TT-BCA", "1. Sửa đổi, bổ sung khoản 8 Điều 3")], "Đăng ký xe ở đâu?")
check("plan: 13/2025 khoản 1-2 Điều 12 ask for TT 51/2025", "Sửa đổi, bổ sung khoản 9 Điều 3" in q["amend_query"], q["amend_query"])
q = PLAN["main"]([chunk_with("108/2026/TT-BCA", "Điều 21. Đổi giấy phép lái xe")], "Đổi GPLX?")
check("plan: a document nobody amends needs no second search", q["need_amend"] == 0)

# 4. Notes for the quote step.
out, _ = blocks_of(chunk_with("79/2024/TT-BCA", "Điều 7. Thời hạn giải quyết"))
check("prepare: note on 79/2024 Điều 7", "LƯU Ý: Điều 7 Thông tư 79/2024/TT-BCA đã được khoản 2 Điều 7 Thông tư "
      "62/2026/TT-BCA (Sửa đổi, bổ sung Điều 7) sửa đổi, hiệu lực từ 18/05/2026." in out["context"])
out, _ = blocks_of(chunk_with("14/2025/TT-BXD", "\nĐiều 9."))
check("prepare: 14/2025 note as before", "LƯU Ý: Điều 9 Thông tư 14/2025/TT-BXD đã được Điều 4 Thông tư 17/2026/TT-BXD "
      "(Sửa đổi, bổ sung khoản 3 của Điều 9) sửa đổi, hiệu lực từ 01/07/2026. Phần bị sửa phải lấy theo Thông tư "
      "17/2026/TT-BXD." in out["context"])
out, _ = blocks_of(chunk_with("36/2024/QH15", "\nĐiều 62."))
check("prepare: repeal note on 36/2024 Điều 62", "khoản 7 Điều 62 Luật 36/2024/QH15 đã bị bãi bỏ bởi khoản 23 Điều 7 "
      "Luật 118/2025/QH15" in out["context"])
out, _ = blocks_of(chunk_with("13/2025/TT-BCA", "1. Sửa đổi, bổ sung khoản 8 Điều 3"))
check("prepare: 13/2025 lines amended again", "đã được điểm a khoản 1 Điều 1 Thông tư 51/2025/TT-BCA sửa đổi lại"
      in out["context"])

# 5. Quotes: old text dropped when the amending text is quoted, labelled otherwise; labels of amending lines.
old = chunk_with("79/2024/TT-BCA", "Điều 7. Thời hạn giải quyết")
new = chunk_with("62/2026/TT-BCA", "2. Sửa đổi, bổ sung Điều 7 như sau:")
_, blocks = blocks_of(old, new)
q_old = quote(blocks, "79/2024/TT-BCA", "30 ngày")
q_new = quote(blocks, "62/2026/TT-BCA", "02 ngày làm việc")
res = verify(blocks, q_old, q_new)
labels = json.loads(res["labels"])
check("verify: old 30-day text dropped", res["count"] == 1 and "30 ngày" not in res["evidence"], res["evidence"][:300])
check("verify: new wording of a whole article cited where it sits in the amended law", labels == [
    "điểm a khoản 1 Điều 7 Thông tư 79/2024/TT-BCA (được sửa đổi, bổ sung bởi khoản 2 Điều 7 Thông tư 62/2026/TT-BCA)"],
    str(labels))
check("verify: its article is the new article", "Thuộc: Điều 7. Thời hạn giải quyết đăng ký xe (Thông tư 79/2024/TT-BCA, "
      "đã sửa đổi)" in res["evidence"], res["evidence"][:300])
res = verify(blocks, quote(blocks, "62/2026/TT-BCA", "b) Cấp lại chứng nhận đăng ký xe"))
check("verify: re-issue is point b", json.loads(res["labels"]) == [
    "điểm b khoản 1 Điều 7 Thông tư 79/2024/TT-BCA (được sửa đổi, bổ sung bởi khoản 2 Điều 7 Thông tư 62/2026/TT-BCA)"],
    res["labels"])
res = verify(blocks, quote(blocks, "62/2026/TT-BCA", "2. Sửa đổi, bổ sung Điều 7 như sau:"))
check("verify: the amending line itself keeps its own label", json.loads(res["labels"])[:1] == [
    "khoản 2 Điều 7 Thông tư 62/2026/TT-BCA (Sửa đổi, bổ sung Điều 7 Thông tư 79/2024/TT-BCA)"], res["labels"])
_, b21 = blocks_of(chunk_with("62/2026/TT-BCA", "“Điều 21. Thủ tục cấp lại"))
res = verify(b21, quote(b21, "62/2026/TT-BCA", "chứng nhận đăng ký xe cấp lại phải thể hiện rõ lần cấp lại; chủ xe"))
check("verify: a new article cut off from its amending line", json.loads(res["labels"])[:1] == [
    "điểm b khoản 2 Điều 21 Thông tư 79/2024/TT-BCA (được sửa đổi, bổ sung bởi khoản 7 Điều 7 Thông tư 62/2026/TT-BCA)"],
    res["labels"])
_, b16 = blocks_of(chunk_with("62/2026/TT-BCA", "4. Sửa đổi, bổ sung khoản 1 Điều 16 như sau:"))
res = verify(b16, quote(b16, "62/2026/TT-BCA", "02 bản chà số máy"))
check("verify: point of a new whole khoản", json.loads(res["labels"])[:1] == [
    "điểm c khoản 1 Điều 16 Thông tư 79/2024/TT-BCA (được sửa đổi, bổ sung bởi khoản 4 Điều 7 Thông tư 62/2026/TT-BCA)"],
    res["labels"])
res = verify(blocks, q_old)
check("verify: old text alone is labelled", "đã được sửa đổi bởi khoản 2 Điều 7 Thông tư 62/2026/TT-BCA"
      in json.loads(res["labels"])[0], res["labels"])
_, blocks = blocks_of(chunk_with("62/2026/TT-BCA", "a) Sửa đổi, bổ sung điểm a khoản 1:"))
res = verify(blocks, quote(blocks, "62/2026/TT-BCA", "a) Sửa đổi, bổ sung điểm a khoản 1:"))
check("verify: lettered amending line", json.loads(res["labels"])[:1] == [
    "điểm a khoản 3 Điều 7 Thông tư 62/2026/TT-BCA (Sửa đổi, bổ sung điểm a khoản 1 Điều 14 Thông tư 79/2024/TT-BCA)"],
    res["labels"])
_, blocks = blocks_of(chunk_with("36/2024/QH15", "\nĐiều 62."))
b62 = next(b for b in blocks)
lines = b62["text"].split("\n")
k7 = next((ln for ln in lines if ln.startswith("7. ")), None)
if k7:
    res = verify(blocks, {"doan": b62["n"], "nguyen_van": k7.strip(". ")})
    check("verify: repealed clause labelled", "đã bị bãi bỏ bởi khoản 23 Điều 7 Luật 118/2025/QH15" in res["labels"],
          res["labels"])
else:
    check("verify: Điều 62 khoản 7 found in its chunk", False)

# 6. The answer check: a number or a citation that no verified quote backs sends the quotes instead.
CHECK = node("check-answer.py")["main"]
point_b = "điểm b khoản 1 Điều 7 Thông tư 79/2024/TT-BCA (được sửa đổi, bổ sung bởi khoản 2 Điều 7 Thông tư 62/2026/TT-BCA)"
args = {"evidence": "[1] (...)\nb) Cấp lại chứng nhận đăng ký xe: Không quá 02 ngày làm việc", "fallback": "FALLBACK",
        "question": "Cấp lại chứng nhận đăng ký xe mất bao lâu?", "labels": json.dumps([point_b], ensure_ascii=False)}
res = CHECK(answer=f"- Không quá 02 ngày làm việc ({point_b}).", **args)
check("check: the label copied is accepted", res["used_fallback"] == 0, str(res))
res = CHECK(answer="- Không quá 02 ngày làm việc (điểm a khoản 1 Điều 7 Thông tư 62/2026/TT-BCA (Sửa đổi, bổ sung Điều 7 "
                   "Thông tư 79/2024/TT-BCA)).", **args)
check("check: a khoản the quotes do not have is refused", res["used_fallback"] == 1
      and res["wrong_citations"] == "điểm a khoản 1 Điều 7 62/2026", str(res))
res = CHECK(answer="- Không quá 02 ngày làm việc (điểm a khoản 1 Điều 7 Thông tư 79/2024/TT-BCA).", **args)
check("check: another point of the same khoản is refused", res["wrong_citations"] == "điểm a khoản 1 Điều 7 79/2024", str(res))
res = CHECK(answer="- Không quá 02 ngày làm việc (Điều 7 Thông tư 79/2024/TT-BCA).", **args)
check("check: the article without khoản or điểm is accepted", res["used_fallback"] == 0, str(res))
res = CHECK(answer="- Không quá 02 ngày làm việc (khoản 2 Điều 9 Luật 36/2024/QH15).", **args)
check("check: an article no quote comes from is refused", res["wrong_citations"] == "khoản 2 Điều 9 36/2024", str(res))
res = CHECK(answer="- Giấy tờ theo quy định tại khoản 2 Điều 16, khoản 2 Điều 17 Thông tư 79/2024/TT-BCA; không quá 02 ngày "
                   f"làm việc ({point_b}).", **dict(args, evidence=args["evidence"] + "; hồ sơ theo khoản 2 Điều 16, "
                                                    "khoản 2 Điều 17 Thông tư này"))
check("check: an article named in the running text is not a source", res["used_fallback"] == 0, str(res))
res = CHECK(answer="- Không quá 02 ngày làm việc (điểm a, điểm b khoản 1 Điều 7 Thông tư 79/2024/TT-BCA).", **args)
check("check: the last point of a list of points is checked", res["used_fallback"] == 0, str(res))
whole = dict(args, labels=json.dumps(["khoản 3 Điều 9 Thông tư 79/2024/TT-BCA"], ensure_ascii=False))
res = CHECK(answer="- Không quá 02 ngày làm việc (điểm a khoản 3 Điều 9 Thông tư 79/2024/TT-BCA).", **whole)
check("check: a point inside a quoted khoản is accepted", res["used_fallback"] == 0, str(res))

print(f"{len(FAILED)} check(s) failed" if FAILED else "all checks passed")
sys.exit(1 if FAILED else 0)
