"""Checks of the gold set tools (gold-precheck.py, gold-review-sheet.py) on the clause trees exported from the test
knowledge base (eval/gold-legal/tree-*.json).

    cd HCC-BE && unset VIRTUAL_ENV && uv run --quiet python ../HCC/scripts/test-gold-tools.py   (HCC-BE's environment has openpyxl)

Prints one line per check and exits 1 when one fails.
"""

import contextlib
import csv
import importlib.util
import io
import json
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
TREES = HERE.parent / "eval" / "gold-legal"
sys.path.insert(0, str(HERE))
FAILED = []

import gold_common as common  # noqa: E402


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


precheck = load("gold_precheck", "gold-precheck.py")
sheet = load("gold_review_sheet", "gold-review-sheet.py")


def check(name, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


D168, D238, D108 = "168/2024/NĐ-CP", "238/2026/NĐ-CP", "108/2026/TT-BCA"
K7C, K7, D7 = f"{D168}#D7.K7.c", f"{D168}#D7.K7", f"{D168}#D7"
trees = precheck.Trees.load(TREES)


def text(key):
    return trees.nodes[key]["text"]


def turn(**changes):
    base = {
        "question": "Xe máy vượt đèn đỏ thì bị phạt bao nhiêu tiền?",
        "ask_date": common.TODAY,
        "expected": "answer",
        "as_of": common.TODAY,
        "as_of_kind": "ask_date",
        "required_nodes": [K7C, K7],
        "allowed_nodes": [D7],
        "quotes": [{"node": K7C, "text": text(K7C)[3:60]}],
        "required_facts": ["từ 4.000.000 đồng đến 6.000.000 đồng"],
        "forbidden_facts": [],
        "required_notes": [],
        "options": [],
        "answer": "Phạt tiền từ 4.000.000 đồng đến 6.000.000 đồng.",
    }
    base.update(changes)
    return base


def row(qid="O-001", group=common.GROUP_PENALTIES, turns=None, tags=(), pair=""):
    return {"id": qid, "group": group, "part": "open", "tags": list(tags), "pair": pair, "turns": turns or [turn()]}


def codes(problems, qid=None):
    return sorted({p["code"] for p in problems if qid is None or p["id"] == qid})


def row_problems(rows):
    return precheck.check(rows, trees, shares=None)[0]


# --- the tests ---------------------------------------------------------------------------------------------------------


def test_quote_one_character_off():
    good = row()
    check("1 a verbatim quote passes", codes(row_problems([good])) == [], str(row_problems([good])))
    bad = row(
        "O-002",
        turns=[
            turn(
                question="Xe gắn máy không chấp hành đèn tín hiệu bị phạt thế nào?",
                quotes=[{"node": K7C, "text": text(K7C)[3:60].replace("đèn", "đen", 1)}],
            )
        ],
    )
    problems = row_problems([good, bad])
    check("1 a quote one character off is reported on its question", codes(problems, "O-002") == ["quote_not_verbatim"], str(problems))
    check("1 the other question has no problem", codes(problems, "O-001") == [])


def test_unknown_node_other_node_and_not_allowed():
    missing = row(turns=[turn(required_nodes=[K7C, f"{D168}#D7.K99"])])
    check("2 an unknown node", "node_missing" in codes(row_problems([missing])))
    other = row(turns=[turn(quotes=[{"node": K7C, "text": text(K7)[3:50]}])])
    check("2 a quote from another node", "quote_other_node" in codes(row_problems([other])))
    form = next(k for k, n in trees.nodes.items() if n["answer_use"] == "form" and n["kind"] == "form")
    unusable = row(turns=[turn(required_nodes=[form], allowed_nodes=[], quotes=[], required_facts=[])])
    check("2 a required node outside the allowed set (a form)", "required_not_allowed" in codes(row_problems([unusable])))


def test_not_in_force_at_date():
    late = f"{D108}#D4.K4"
    q = turn(required_nodes=[late], allowed_nodes=[], quotes=[], required_facts=[], ask_date="2027-01-15", as_of="2027-01-15")
    check("3 a rule not yet applied at the date", "not_in_force_at_date" in codes(row_problems([row(turns=[q])])))
    q = dict(q, ask_date="2027-03-02", as_of="2027-03-02")
    check("3 the same rule after its date", "not_in_force_at_date" not in codes(row_problems([row(turns=[q])])))
    q = dict(q, expected="not_in_force")
    check("3 'not in force' for a rule in force", "expected_not_in_force_but_in_force" in codes(row_problems([row(turns=[q])])))


def test_not_in_force_for_a_deferred_part():
    """A node in force in part (its other part deferred by an effect rule) can be 'not in force' for a question about the
    deferred part, when the turn also requires the clause that defers it and the question's date is before that day."""
    point, deferring = f"{D238}#D11.K1.Q1.K9a.b", f"{D238}#D18.Q1.K3"

    def deferred_turn(required, day):
        return turn(
            required_nodes=required,
            allowed_nodes=[],
            quotes=[],
            required_facts=[],
            ask_date=day,
            as_of=day,
            expected="not_in_force",
        )

    found = codes(row_problems([row(turns=[deferred_turn([point, deferring], "2027-06-01")])]))
    check("3 the deferred part of a node in force in part, with the deferring clause", "expected_not_in_force_but_in_force" not in found)
    found = codes(row_problems([row(turns=[deferred_turn([point], "2027-06-01")])]))
    check("3 the same without the deferring clause", "expected_not_in_force_but_in_force" in found)
    found = codes(row_problems([row(turns=[deferred_turn([point, deferring], "2028-03-01")])]))
    check("3 the same after the deferred day", "expected_not_in_force_but_in_force" in found)
    annex, identification = f"{D108}#PL1.A.I.2.1", f"{D108}#D41.K5"
    found = codes(row_problems([row(turns=[deferred_turn([annex, identification], "2026-12-20")])]))
    check("3 a deferring rule that names an ancestor of the node", "expected_not_in_force_but_in_force" not in found)


def test_fact_values_and_units():
    deadline = f"{D108}#D21.K3.c"
    q = turn(required_nodes=[deadline], allowed_nodes=[], quotes=[], required_facts=["5 ngày làm việc"])
    check("4 '5 ngày làm việc' is not '2,5 ngày làm việc'", "fact_missing" in codes(row_problems([row(turns=[q])])))
    q = dict(q, required_facts=["2,5 ngày làm việc"])
    check("4 '2,5 ngày làm việc' is found in the text", codes(row_problems([row(turns=[q])])) == [], str(row_problems([row(turns=[q])])))
    expired = f"{D168}#D18.K8.a"
    q = turn(required_nodes=[expired], allowed_nodes=[], quotes=[], required_facts=["01 tháng"])
    check("4 the right value in the wrong unit (tháng for năm)", "fact_missing" in codes(row_problems([row(turns=[q])])))
    q = dict(q, required_facts=["01 năm"])
    check("4 the right value and unit", "fact_missing" not in codes(row_problems([row(turns=[q])])))
    q = turn(required_facts=["bốn triệu"])
    check("4 an unreadable fact", "fact_unreadable" in codes(row_problems([row(turns=[q])])))
    open_ended = f"{D168}#D7.K2.g"  # "trẻ em dưới 12 tuổi": a fact with no lower end
    q = turn(required_nodes=[open_ended, f"{D168}#D7.K2"], allowed_nodes=[], quotes=[], required_facts=["từ 400.000 đồng đến 600.000 đồng"])
    try:
        found = codes(row_problems([row(turns=[q])]))
    except Exception as exc:  # noqa: BLE001
        found = [f"crash {type(exc).__name__}"]
    check("4 a node with an open-ended fact (dưới 12 tuổi) is read", found == [], str(found))


def test_allocation_duplicates_and_quotas():
    a, b = common.GROUP_PENALTIES, common.GROUP_COLLOQUIAL
    rows = [row("O-001"), row("O-002", turns=[turn(question="Đi xe máy vượt đèn đỏ bị phạt mấy triệu?")])]
    problems, _ = precheck.check(rows, trees, shares={a: 2, b: 1})
    check("5 a group one question short", any(p["code"] == "group_count" and b in p["detail"] for p in problems), str(problems))
    rows.append(row("O-003", group=b, turns=[turn(question="  xe máy VƯỢT đèn đỏ thì bị phạt bao nhiêu tiền? ")], tags=["colloquial"]))
    problems, _ = precheck.check(rows, trees, shares={a: 2, b: 1})
    check("5 the same question twice", "duplicate_question" in codes(problems), str(problems))
    quota = [p["code"] for p in precheck.quota_problems(rows)]
    check("5 each cross-cutting quota is its own problem", sorted(quota) == ["quota_multi_turn", "quota_other_date"], str(quota))
    refusals = [
        row(
            f"O-{i:03}",
            group=common.GROUP_OUTSIDE,
            turns=[
                turn(
                    expected="refuse",
                    required_nodes=[],
                    allowed_nodes=[],
                    quotes=[],
                    required_facts=[],
                    question=f"Lệ phí đổi bằng lái số {i}?",
                )
            ],
        )
        for i in range(4)
    ]
    quota = [p["code"] for p in precheck.quota_problems(refusals)]
    check("5 too many refusals and ask-backs", "quota_refuse_ask" in quota and "quota_colloquial" in quota, str(quota))
    no_date = row(turns=[turn(ask_date="")])
    check("5 a turn without an ask date", "no_ask_date" in codes(row_problems([no_date])))


def test_colloquial_overlap():
    copied = row(group=common.GROUP_COLLOQUIAL, tags=["colloquial"], turns=[turn(question=text(K7C)[3:])])
    problems, stats = precheck.check([copied], trees, shares=None)
    check("6 a colloquial question copying the clause", "overlap_too_high" in codes(problems), str(problems))
    check("6 the overlap of each colloquial question is reported", stats["overlap"].get("O-001", 0) > 0.3, str(stats["overlap"]))
    plain = row(
        group=common.GROUP_COLLOQUIAL, tags=["colloquial"], turns=[turn(question="chạy xe máy thấy đèn đỏ mà cứ chạy qua thì sao ạ")]
    )
    check(
        "6 a question in everyday words passes",
        "overlap_too_high" not in codes(row_problems([plain])),
        str(precheck.check([plain], trees)[1]),
    )


def test_amended_pairs():
    old, new = f"{D168}#D20.K5.l", f"{D238}#D7.K1.c.Q1.l"
    before = turn(
        question="Trước 15/8/2026 xe khách không lắp camera bị phạt gì?",
        ask_date="2026-08-01",
        as_of="2026-08-01",
        required_nodes=[old],
        allowed_nodes=[],
        quotes=[],
        required_facts=[],
    )
    after = turn(
        question="Sau 15/8/2026 xe khách không lắp camera bị phạt gì?",
        ask_date="2026-09-01",
        as_of="2026-09-01",
        expected="answer_conditional",
        required_nodes=[new],
        allowed_nodes=[],
        quotes=[],
        required_facts=[],
    )
    group = common.GROUP_238
    pair = [row("O-101", group, [before], tags=["other_date"], pair="P1"), row("O-102", group, [after], tags=["other_date"], pair="P1")]
    check("7 a before/after pair passes", codes(row_problems(pair)) == [], str(row_problems(pair)))
    check("7 half a pair", "pair_238_incomplete" in codes(row_problems(pair[:1])))
    stale = [pair[0], row("O-102", group, [dict(after, required_nodes=[old])], tags=["other_date"], pair="P1")]
    check(
        "7 the question after the date still asks for the original node",
        "pair_238_original_after" in codes(row_problems(stale)),
        str(row_problems(stale)),
    )


def test_deferred_milestones():
    """Each deferred milestone needs a question before and after it about a node deferred to it, whether the node's own
    effect changes on that day (01/01/2028) or only an effect rule names the day and leaves the node depending on another
    law (01/01/2029)."""

    def effect_turn(key, day, expected):
        return turn(
            question=f"Quy định {key} áp dụng ngày {day}?",
            ask_date=day,
            as_of=day,
            expected=expected,
            required_nodes=[key],
            allowed_nodes=[],
            quotes=[],
            required_facts=[],
        )

    group = common.GROUP_EFFECT_168
    early, late = f"{D238}#D11.K1.Q1.K9a.b", f"{D238}#D7.K1.d.Q1.n"
    rows = [
        row("O-201", group, [effect_turn(early, "2027-06-01", "answer_conditional")], tags=["other_date"]),
        row("O-202", group, [effect_turn(early, "2028-03-01", "answer")], tags=["other_date"]),
        row("O-203", group, [effect_turn(late, "2028-06-01", "answer_conditional")], tags=["other_date"]),
        row("O-204", group, [effect_turn(late, "2029-03-01", "answer_conditional")], tags=["other_date"]),
    ]
    found = precheck.milestone_problems(rows, trees)
    check("7 a question before and after each deferred milestone passes", found == [], str(found))
    found = precheck.milestone_problems(rows[:2], trees)
    check(
        "7 no question about the milestone an effect rule names (01/01/2029)",
        [p["detail"] for p in found if p["code"] == "milestone_pair_missing"] == ["2029-01-01"],
        str(found),
    )
    eager = [row("O-203", group, [effect_turn(late, "2028-06-01", "answer")], tags=["other_date"]), rows[3]]
    found = precheck.milestone_problems(rows[:2] + eager, trees)
    check("7 'answer' before the milestone an effect rule names", "milestone_before_behaviour" in codes(found), str(found))


def filled(xlsx, verdicts, edits=None):
    import openpyxl

    book = openpyxl.load_workbook(xlsx)
    ws = book[sheet.REVIEW_SHEET]
    head = [c.value for c in ws[1]]
    for r in range(2, ws.max_row + 1):
        key = (ws.cell(r, head.index("Mã câu") + 1).value, int(ws.cell(r, head.index("Lượt") + 1).value))
        for column, value in {"Đúng/Sai/Sửa": verdicts.get(key, ""), **(edits or {}).get(key, {})}.items():
            ws.cell(r, head.index(column) + 1).value = value
    book.save(xlsx)


def review_set():
    second = turn(
        question="Xe máy chở người không đội mũ bảo hiểm phạt bao nhiêu?",
        required_nodes=[f"{D168}#D7.K2.h", f"{D168}#D7.K2"],
        allowed_nodes=[D7],
        quotes=[{"node": f"{D168}#D7.K2.h", "text": text(f"{D168}#D7.K2.h")[3:40]}],
        required_facts=["từ 400.000 đồng đến 600.000 đồng"],
        answer="Phạt tiền từ 400.000 đồng đến 600.000 đồng.",
    )
    return [row("O-001"), row("O-002", turns=[second])]


def test_export_then_import():
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        draft = folder / "gold-open-draft.jsonl"
        precheck.write_rows(draft, review_set())
        xlsx, out = folder / "review.xlsx", folder / "gold-open-approved.json"
        sheet.export(precheck.read_rows(draft), trees, xlsx, folder / "review.csv", cross=["O-002"])
        all_right = {("O-001", 1): "Đúng", ("O-002", 1): "Đúng"}
        filled(xlsx, all_right)
        ok, problems = sheet.import_review(xlsx, draft, trees, out, reviewer="Người duyệt", day="2026-12-20")
        approved = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        check("8 every row right gives the approved set", ok and len(approved.get("questions", [])) == 2, str(problems))
        out.unlink(missing_ok=True)
        filled(xlsx, {("O-001", 1): "Đúng"})
        ok, problems = sheet.import_review(xlsx, draft, trees, out, reviewer="Người duyệt", day="2026-12-20")
        check("8 a row left undecided fails", not ok and not out.exists() and "undecided" in codes(problems), str(problems))
        bad_quote = f"{trees.label(K7C)}: «{text(K7C)[3:60]}x»"
        filled(xlsx, {("O-001", 1): "Sửa", ("O-002", 1): "Đúng"}, {("O-001", 1): {"Câu trích nguyên văn": bad_quote}})
        ok, problems = sheet.import_review(xlsx, draft, trees, out, reviewer="Người duyệt", day="2026-12-20")
        check(
            "8 a corrected row with a quote not verbatim fails the check", not ok and "quote_not_verbatim" in codes(problems), str(problems)
        )
        filled(xlsx, all_right, {("O-002", 1): {"Duyệt chéo": "Sai", "Ghi chú duyệt chéo": ""}})
        ok, problems = sheet.import_review(xlsx, draft, trees, out, reviewer="Người duyệt", day="2026-12-20")
        check("8 a cross review that disagrees needs a conclusion", not ok and "cross_without_conclusion" in codes(problems), str(problems))


def test_csv_columns_and_bom():
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        sheet.export(review_set(), trees, folder / "review.xlsx", folder / "review.csv")
        raw = (folder / "review.csv").read_bytes()
        check("9 the CSV starts with a BOM", raw.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
        check("9 the CSV columns in order", rows[0] == sheet.REVIEW_COLUMNS, str(rows[0]))
        check("9 Vietnamese text survives", any("vượt đèn đỏ" in cell for cell in rows[1]))
        import openpyxl

        names = openpyxl.load_workbook(folder / "review.xlsx").sheetnames
        check("9 the workbook has its four sheets", names == sheet.SHEETS, str(names))


def test_addresses_to_nodes():
    key, code = trees.address("điểm c khoản 7 Điều 7 Nghị định 168/2024/NĐ-CP", "2026-10-01")
    check("10 a plain address", key == K7C and code is None, f"{key} {code}")
    inserted = "điểm b khoản 9a Điều 32 Nghị định 168/2024/NĐ-CP"
    check("10 an inserted point after its date", trees.address(inserted, "2026-09-01") == (f"{D238}#D11.K1.Q1.K9a.b", None))
    check("10 an inserted point before its date", trees.address(inserted, "2026-08-01") == (None, "address_not_yet"))
    replaced = "điểm l khoản 5 Điều 20 Nghị định 168/2024/NĐ-CP"
    check("10 a replaced point before its date", trees.address(replaced, "2026-08-01") == (f"{D168}#D20.K5.l", None))
    check("10 a replaced point after its date", trees.address(replaced, "2026-09-01") == (f"{D238}#D7.K1.c.Q1.l", None))
    check(
        "10 an address that does not exist",
        trees.address("điểm z khoản 7 Điều 7 Nghị định 168/2024/NĐ-CP", "2026-10-01") == (None, "address_unknown"),
    )
    check("10 a text that is not an address", trees.address("Điều bảy", "2026-10-01") == (None, "address_unreadable"))


SECRET = ["CÂU HỎI BÍ MẬT MỘT", "ĐÁP ÁN BÍ MẬT HAI", "điểm z khoản 7 Điều 7 Nghị định 168/2024/NĐ-CP"]


def sealed_file(folder, broken):
    import openpyxl

    path = folder / "niem-phong.xlsx"
    sheet.sealed_template(path)
    book = openpyxl.load_workbook(path)
    ws = book["Câu niêm phong"]
    values = {
        "Mã câu": "N-001",
        "Nhóm": common.GROUP_PENALTIES,
        "Lượt": 1,
        "Câu hỏi": SECRET[0],
        "Ngày hỏi": common.TODAY,
        "Hành vi mong đợi": "trả lời",
        "Mốc ngày áp dụng": common.TODAY,
        "Loại mốc": "ngày hỏi",
        "Nguồn bắt buộc": "điểm c khoản 7 Điều 7 Nghị định 168/2024/NĐ-CP\nkhoản 7 Điều 7 Nghị định 168/2024/NĐ-CP",
        "Nguồn được phép thêm": "",
        "Ý bắt buộc": "từ 4.000.000 đồng đến 6.000.000 đồng",
        "Ý cấm": "",
        "Ghi chú bắt buộc": "",
        "Lựa chọn khi hỏi lại": "",
        "Đáp án ngắn": SECRET[1],
        "Người soạn": "A",
        "Ngày soạn": "2026-12-20",
    }
    head = [c.value for c in ws[1]]
    for column, value in values.items():
        ws.cell(3, head.index(column) + 1).value = value
    if broken:
        for column, value in {
            **values,
            "Mã câu": "N-002",
            "Câu hỏi": SECRET[0] + " B",
            "Nguồn bắt buộc": SECRET[2],
            "Ý bắt buộc": "5 ngày làm việc",
        }.items():
            ws.cell(4, head.index(column) + 1).value = value
    book.save(path)
    return path


def run_main(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = precheck.main(argv)
    return code, out.getvalue()


def test_sealed_prints_only_rows_and_codes():
    with tempfile.TemporaryDirectory() as folder:
        path = sealed_file(pathlib.Path(folder), broken=True)
        code, output = run_main(["--sealed", str(path), "--trees", str(TREES), "--no-set-checks"])
        check("11 a sealed file with errors fails", code == 1, output)
        check("11 the output names the row and the code", re.search(r"dòng 4: address_unknown", output) is not None, output)
        check("11 the output holds no text of the file", not any(s.lower() in output.lower() for s in SECRET), output)
        lines = [line for line in output.splitlines() if line.strip()]
        allowed = re.compile(r"^((dòng|nhóm) \d+: [a-z0-9_]+|cả file: [a-z0-9_]+|\d+ dòng, \d+ câu, \d+ lỗi)$")
        check("11 every line is a row number with a code, or a count", all(allowed.match(line) for line in lines), output)


def test_allowed_computed():
    first = precheck.allowed_computed(turn(), trees)
    second = precheck.allowed_computed(turn(), trees)
    check("12 the same result twice", first == second and first == sorted(first))
    expected = {K7C, K7, D7, f"{D168}#D7.K13.b", f"{D168}#D54.K1", f"{D168}#D54.K2"}
    check("12 parents, companions and the act's transitional provisions", expected <= set(first), str(sorted(expected - set(first))))
    check("12 no near-duplicate point of another vehicle", f"{D168}#D6.K9.b" not in first)
    check("12 the rule of effect of the act", f"{D168}#D53.K1" in first)
    papers = precheck.allowed_computed(turn(required_nodes=[f"{D168}#D48.K3.c"], allowed_nodes=[]), trees)
    check("12 the statement that worded an opening line", f"{D238}#D19.K11" in papers)
    earlier = precheck.allowed_computed(turn(required_nodes=[f"{D168}#D48.K3.c"], allowed_nodes=[], as_of="2026-08-01"), trees)
    check("12 no statement before the amending act applies", f"{D238}#D19.K11" not in earlier)


def test_applies_to():
    two = f"{D168}#D12.K3"
    q = turn(required_nodes=[two], allowed_nodes=[], quotes=[], required_facts=["từ 250.000 đồng đến 350.000 đồng"])
    check(
        "13 a fine of a clause with two frames needs whom it applies to", "fact_needs_applies_to" in codes(row_problems([row(turns=[q])]))
    )
    q = dict(q, required_facts=["từ 500.000 đồng đến 700.000 đồng, cá nhân"])
    check("13 the organisations' frame written for individuals", "fact_applies_to_mismatch" in codes(row_problems([row(turns=[q])])))
    q = dict(q, required_facts=["từ 250.000 đồng đến 350.000 đồng, cá nhân"])
    check("13 the individuals' frame", codes(row_problems([row(turns=[q])])) == [], str(row_problems([row(turns=[q])])))
    check("13 a point's fine read on the opening line", codes(row_problems([row()])) == [])
    q = turn(forbidden_facts=["từ 4.000.000 đồng đến 6.000.000 đồng"])
    check("13 a forbidden fact equal to a required one", "forbidden_is_required" in codes(row_problems([row(turns=[q])])))


def test_source_stamp_and_computed():
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        draft = folder / "gold-open-draft.jsonl"
        precheck.write_rows(draft, review_set())
        xlsx, out = folder / "review.xlsx", folder / "gold-open-approved.json"
        sheet.export(precheck.read_rows(draft), trees, xlsx, folder / "review.csv")
        filled(xlsx, {("O-001", 1): "Đúng", ("O-002", 1): "Đúng"})
        sheet.import_review(xlsx, draft, trees, out, reviewer="Người duyệt", day="2026-12-20")
        approved = json.loads(out.read_text(encoding="utf-8"))
        stamp = approved.get("sources", {}).get(D168, {})
        check(
            "14 the approved set carries the source hashes",
            stamp.get("corrections_sha256") == trees.headers[D168]["version"]["corrections_sha256"] and stamp.get("sources"),
            str(stamp),
        )
        check("14 the tree at approval is kept", (folder / "tree-at-approval.json").exists())
        computed_path = folder / "gold-open-computed.json"
        code, output = run_main([str(out), "--trees", str(TREES), "--no-set-checks", "--computed-out", str(computed_path)])
        computed = json.loads(computed_path.read_text(encoding="utf-8")) if computed_path.exists() else {}
        check(
            "14 the computed file has the set's hash and the revision",
            code == 0 and computed.get("gold_sha256") == common.sha256_file(out) and computed.get("kb_revision") == trees.kb_revision,
            output,
        )
        near = computed.get("turns", {}).get("O-001#1", {}).get("near_duplicates", [])
        check("14 the computed turn names the near-duplicates of its required point", f"{D168}#D6.K9.b" in near, str(near))
        check("14 the computed file is current", common.computed_problem(computed, common.sha256_file(out), trees.kb_revision) is None)
        check(
            "14 another revision makes it stale",
            common.computed_problem(computed, common.sha256_file(out), trees.kb_revision + 1) is not None,
        )
        changed = folder / "trees"
        changed.mkdir()
        for file in common.tree_files(TREES):
            tree = json.loads(file.read_text(encoding="utf-8"))
            if tree["doc"] == D168:
                tree["version"]["corrections_sha256"] = "0" * 64
                for node in tree["nodes"]:
                    if node["key"] == f"{D168}#D7.K2.h":
                        node["text"] += " (đính chính)"
            (changed / file.name).write_text(json.dumps(tree, ensure_ascii=False), encoding="utf-8")
        code, output = run_main([str(out), "--trees", str(changed), "--no-set-checks", "--computed-out", str(folder / "c2.json")])
        check(
            "14 a changed source is reported with the questions whose nodes changed",
            code == 1 and "sources_changed" in output and "O-002" in output and "O-001" not in output,
            output,
        )


def test_trees_beside_an_approved_set():
    """The approved set and its tree at approval sit beside the act trees: only the act trees are read as trees."""
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        for file in common.tree_files(TREES):
            (folder / file.name).write_bytes(file.read_bytes())
        (folder / "tree-at-approval.json").write_text(json.dumps({"format": 1, "nodes": {}}), encoding="utf-8")
        loaded = precheck.Trees.load(folder)
        same = sorted(loaded.headers) == sorted(trees.headers)
        check("15 the tree at approval is not read as an act tree", same, str(sorted(loaded.headers)))


def test_group_behaviours():
    case = row(group=common.GROUP_CASE, turns=[turn(expected="refuse", required_nodes=[], allowed_nodes=[], quotes=[], required_facts=[])])
    check("15 a 'conclusion for a case' question refused", "group_behaviour" in codes(row_problems([case])))
    picture = f"{D108}#PL9.1"
    q = turn(required_nodes=[picture], allowed_nodes=[], quotes=[], required_facts=[], ask_date="2027-03-02", as_of="2027-03-02")
    check(
        "15 a picture question without its note",
        "group_note_missing" in codes(row_problems([row(group=common.GROUP_PICTURE_OR_FORM, turns=[q])])),
    )
    q = dict(q, required_notes=["image_not_ingested"])
    check(
        "15 a picture question with its note",
        codes(row_problems([row(group=common.GROUP_PICTURE_OR_FORM, turns=[q])])) == [],
        str(row_problems([row(group=common.GROUP_PICTURE_OR_FORM, turns=[q])])),
    )
    plain = turn(required_notes=["image_not_ingested"])
    check(
        "15 a note the required node does not carry",
        "note_not_on_node" in codes(row_problems([row(group=common.GROUP_PICTURE_OR_FORM, turns=[plain])])),
    )


def test_sealed_computed_file():
    with tempfile.TemporaryDirectory() as folder:
        path = sealed_file(pathlib.Path(folder), broken=False)
        code, output = run_main(["--sealed", str(path), "--trees", str(TREES), "--no-set-checks"])
        beside = path.with_name(path.stem + ".computed.json")
        check("16 a clean sealed file passes and writes its computed file beside it", code == 0 and beside.exists(), output)
        raw = beside.read_text(encoding="utf-8") if beside.exists() else ""
        data = json.loads(raw) if raw else {}
        check(
            "16 the computed file holds only ids, nodes and the revision stamp",
            set(data) == {"format", "sealed_sha256", "dataset_id", "kb_revision", "turns"}
            and list(data["turns"]) == ["N-001#1"]
            and set(data["turns"]["N-001#1"]) == {"required_nodes", "allowed_nodes", "allowed_computed", "near_duplicates", "phrase_edits"},
            raw[:300],
        )
        check("16 no question or answer text in it", not any(s.lower() in raw.lower() for s in SECRET[:2]))


TESTS = [
    test_quote_one_character_off,
    test_unknown_node_other_node_and_not_allowed,
    test_not_in_force_at_date,
    test_not_in_force_for_a_deferred_part,
    test_fact_values_and_units,
    test_allocation_duplicates_and_quotas,
    test_colloquial_overlap,
    test_amended_pairs,
    test_deferred_milestones,
    test_export_then_import,
    test_csv_columns_and_bom,
    test_addresses_to_nodes,
    test_sealed_prints_only_rows_and_codes,
    test_allowed_computed,
    test_applies_to,
    test_source_stamp_and_computed,
    test_trees_beside_an_approved_set,
    test_group_behaviours,
    test_sealed_computed_file,
]

if __name__ == "__main__":
    for test in TESTS:
        try:
            test()
        except Exception as exc:  # a broken check is a failed check
            check(test.__name__, False, f"{type(exc).__name__}: {exc}")
    print(f"{len(FAILED)} check(s) failed" if FAILED else "all checks passed")
    sys.exit(1 if FAILED else 0)
