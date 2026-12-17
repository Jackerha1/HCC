"""Checks of the legal grader (scripts/run-legal-eval.py) on hand-written traces of the answer-trace contract, and of the
fixed number matching of the old 30-question grader (scripts/run-chatbot-eval.py).

    cd HCC-BE && unset VIRTUAL_ENV && uv run --quiet python ../HCC/scripts/test-eval-grading.py   (the sealed part reads XLSX)

Prints one line per check and exits 1 when one fails.
"""

import contextlib
import importlib.util
import io
import json
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parent
TREES = PROJECT / "eval" / "gold-legal"
sys.path.insert(0, str(HERE))
FAILED = []

import gold_common as common  # noqa: E402

TREES_REVISION = json.loads(common.tree_files(TREES)[0].read_text(encoding="utf-8"))["kb_revision"]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


grader = load("run_legal_eval", "run-legal-eval.py")
old = load("run_chatbot_eval", "run-chatbot-eval.py")
sheet = load("gold_review_sheet", "gold-review-sheet.py")


def check(name, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


D168, D238, D108 = "168/2024/NĐ-CP", "238/2026/NĐ-CP", "108/2026/TT-BCA"
K7C, K7, D7, K13B = f"{D168}#D7.K7.c", f"{D168}#D7.K7", f"{D168}#D7", f"{D168}#D7.K13.b"
DAY = common.TODAY
FINE = "Mức phạt tiền (theo khoản 7 Điều 7 Nghị định 168/2024/NĐ-CP): từ 4.000.000 đồng đến 6.000.000 đồng."


# --- hand-written traces ---------------------------------------------------------------------------------------------------


def part(kind, text="", node=None, note_kind=None):
    out = {"kind": kind, "text": text, "node_key": node}
    if kind == "note":
        out["note_kind"] = note_kind
    return out


def shown(low, high, unit, node, applies_to=None, kind="fine"):
    return {"kind": kind, "low": low, "high": high, "unit": unit, "applies_to": applies_to, "node_key": node, "inherited_from": None}


def answer_parts(claim="Xe mô tô vượt đèn đỏ bị phạt tiền từ 4.000.000 đồng đến 6.000.000 đồng và bị trừ 4 điểm.", extra=()):
    return [
        part("as_of", "Áp dụng quy định có hiệu lực tại ngày 20/12/2026 (ngày hỏi)."),
        part("claim", claim, K7C),
        part("facts", FINE, K7C),
        part("quote", "> «7. Phạt tiền từ 4.000.000 đồng đến 6.000.000 đồng đối với người điều khiển xe…»", K7),
        part("label", "Nguồn: khoản 7 Điều 7 Nghị định 168/2024/NĐ-CP", K7),
        part("quote", "> «c) Không chấp hành hiệu lệnh của đèn tín hiệu giao thông;»", K7C),
        part("label", "Nguồn: điểm c khoản 7 Điều 7 Nghị định 168/2024/NĐ-CP", K7C),
        part("facts", "Số điểm bị trừ: 4 điểm.", K13B),
        part("quote", "> «b) Thực hiện hành vi quy định tại … điểm c khoản 7 … bị trừ điểm giấy phép lái xe 04 điểm;»", K13B),
        *extra,
        part(
            "fixed_note", "Nội dung trên là quy định của văn bản; việc áp dụng vào một vụ việc cụ thể do cơ quan có thẩm quyền quyết định."
        ),
    ]


def trace(
    outcome="answered", cited=None, parts=None, facts=None, as_of=DAY, as_of_kind="ask_date", options=(), provisional=False, revision=7
):
    cited = [K7C, K7, K13B] if cited is None else cited
    return {
        "message_id": "m",
        "trace_id": "t",
        "outcome": outcome,
        "as_of": as_of,
        "as_of_kind": as_of_kind,
        "cited": [{"node_key": k, "role": "required", "via": {"relation": "matched", "from": ""}} for k in cited],
        "answer_parts": answer_parts() if parts is None else parts,
        "facts_shown": [shown(4000000, 6000000, "đồng", K7C), shown(4, 4, "điểm", K13B, kind="points")] if facts is None else facts,
        "options": list(options),
        "kb_revision": revision,
        "synonym_version": "s7",
        "model": "google/gemma-4-31b-it",
        "provider": "openrouter",
        "provisional": provisional,
    }


def gold_turn(**changes):
    base = {
        "question": "Xe máy vượt đèn đỏ thì bị phạt bao nhiêu tiền và trừ mấy điểm?",
        "ask_date": DAY,
        "expected": "answer",
        "as_of": DAY,
        "as_of_kind": "ask_date",
        "required_nodes": [K7C, K7, K13B],
        "allowed_nodes": [D7],
        "quotes": [],
        "required_facts": ["từ 4.000.000 đồng đến 6.000.000 đồng", "4 điểm"],
        "forbidden_facts": [],
        "required_notes": [],
        "options": [],
        "answer": "",
    }
    base.update(changes)
    return base


ALLOWED = {
    "allowed_computed": sorted([K7C, K7, D7, K13B, f"{D168}#D7.K13", f"{D168}#D53.K1"]),
    "near_duplicates": [f"{D168}#D6.K9.b", f"{D168}#D8.K7.c"],
    "phrase_edits": {},
}


def categories(problems):
    return sorted({p["category"] for p in problems})


def graded(turn=None, tr=None, computed=None):
    return grader.grade_turn(turn or gold_turn(), tr if tr is not None else trace(), computed or ALLOWED)


# --- the tests ---------------------------------------------------------------------------------------------------------------


def test_question_8_is_not_failed_by_two_and_a_half_days():
    questions = json.loads((PROJECT / "eval" / "questions-30.json").read_text(encoding="utf-8"))
    rows = questions if isinstance(questions, list) else questions["questions"]
    forbidden = next(r for r in rows if r["id"] == 8)["turns"][0]["must_not"]
    results = json.loads((PROJECT / "eval" / "results-hcc-verified-261215-kb168.json").read_text(encoding="utf-8"))["results"]
    answer = next(r for r in results if r["id"] == 8)["turns"][0]["answer"]
    check(
        "1 the stored answer of question 8 no longer hits the forbidden pattern",
        not any(old.matches(b, old.norm(answer)) for b in forbidden),
        str(forbidden),
    )
    check("1 'trong 5 ngày làm việc' still hits it", any(old.matches(b, old.norm("trong 5 ngày làm việc")) for b in forbidden))
    check("1 '05 ngày làm việc' still hits it", any(old.matches(b, old.norm("cấp trong 05 ngày làm việc")) for b in forbidden))
    check(
        "1 a plain pattern starting with a digit keeps its number boundary",
        not old.matches("5 ngày", old.norm("2,5 ngày"))
        and not old.matches("5 ngày", old.norm("15 ngày"))
        and old.matches("5 ngày", old.norm("trong 5 ngày")),
    )


def test_value_unit_pairs():
    pairs = common.pairs
    check("2 4.000.000 đồng = 4 triệu đồng", pairs("4.000.000 đồng") == pairs("4 triệu đồng"))
    check("2 02 điểm = 2 điểm", pairs("02 điểm") == pairs("2 điểm"))
    check("2 2,5 ngày ≠ 5 ngày", pairs("2,5 ngày") != pairs("5 ngày"))
    check("2 14.000.000 đồng ≠ 4.000.000 đồng", pairs("14.000.000 đồng") != pairs("4.000.000 đồng"))
    check("2 06 tháng ≠ 6 năm", pairs("06 tháng") != pairs("6 năm"))
    check("2 a range is one pair", pairs("từ 4.000.000 đồng đến 6.000.000 đồng") == {((4000000, 6000000), "đồng")})
    row = "> «Thời gian làm bài (phút) \\| 33 \\| 40 \\| 47 \\| 53»"
    check("2 a table row's head unit is the unit of its cells", {((47,), "phút"), ((53,), "phút")} <= pairs(row))
    check("2 no unit at the head of a row: its cells are bare numbers", pairs("> «Số câu hỏi \\| 50 \\| 60»") == set())


def test_behaviour_grading():
    outcomes = {
        "answer": "answered",
        "answer_conditional": "answered_with_conditions",
        "ask_subject": "asked_back",
        "refuse": "refused",
        "not_in_force": "not_in_force",
    }
    for expected, outcome in outcomes.items():
        others = [o for o in [*outcomes.values(), "quote_only"] if o != outcome and not (expected == "answer" and o == "quote_only")]
        right = grader.behaviour_problems(gold_turn(expected=expected), trace(outcome=outcome))
        wrong = [o for o in others if not grader.behaviour_problems(gold_turn(expected=expected), trace(outcome=o))]
        check(f"3 '{expected}' takes only {outcome}", right == [] and wrong == [], f"{right} {wrong}")
    check("3 a quote-only answer is an answer", grader.behaviour_problems(gold_turn(), trace(outcome="quote_only")) == [])
    refused = graded(tr=trace(outcome="refused", cited=[], parts=[part("refusal", "Không tìm thấy.")], facts=[]))
    check("3 refusing a question the knowledge base answers is a wrong refusal", "wrong_refusal" in categories(refused), str(refused))


def test_node_outside_allowed_fails():
    problems = graded(tr=trace(cited=[K7C, K7, K13B, f"{D168}#D12.K3"]))
    check("4 a node outside the allowed set is a wrong source", categories(problems) == ["wrong_source"], str(problems))
    check("4 the answer as written passes", graded() == [], str(graded()))


def test_wrong_subject_article_fails():
    expected, wrong = f"{D108}#D21.K3.c", f"{D108}#D23.K3.c"
    turn = gold_turn(required_nodes=[expected], allowed_nodes=[], required_facts=[])
    computed = {"allowed_computed": [expected, f"{D108}#D21.K3", f"{D108}#D21"], "near_duplicates": [wrong], "phrase_edits": {}}
    parts = [
        part("as_of", "Áp dụng tại ngày 20/12/2026."),
        part("claim", "Trả giấy phép trong thời hạn 01 ngày.", wrong),
        part("quote", "> «c) … trong thời hạn 01 ngày …»", wrong),
        part("fixed_note", "x"),
    ]
    problems = grader.grade_turn(turn, trace(cited=[wrong], parts=parts, facts=[shown(1, 1, "ngày", wrong, kind="deadline")]), computed)
    check("5 the same clause of another article is a wrong subject", "wrong_subject" in categories(problems), str(problems))


def test_missing_required_node_is_incomplete():
    problems = graded(tr=trace(cited=[K7C, K7]))
    check("6 the points clause not cited is incomplete", "incomplete" in categories(problems), str(problems))


def test_not_in_force_names_the_provision_asked():
    """A not-in-force answer quotes the effect sentence and names the provision asked about in an effect note on its node;
    that provision is never quoted or cited. Naming it satisfies the required node; naming another one does not."""
    rule = f"{D168}#D53.K1"
    turn = gold_turn(expected="not_in_force", required_nodes=[K7C, rule], required_facts=[])

    def parts_naming(key):
        return [
            part("as_of", "Áp dụng quy định có hiệu lực tại ngày 20/12/2026 (ngày hỏi)."),
            part("effect_note", "Tại mốc ngày 20/12/2026 (ngày hỏi), quy định phù hợp chưa được áp dụng."),
            part("effect_note", "Quy định được hỏi: điểm c khoản 7 Điều 7 (chưa được áp dụng tại mốc ngày này).", key),
            part("quote", "> «1. Nghị định này có hiệu lực thi hành từ ngày 01 tháng 01 năm 2025.»", rule),
            part("label", "Nguồn: khoản 1 Điều 53 Nghị định 168/2024/NĐ-CP", rule),
        ]

    named = grader.grade_turn(turn, trace(outcome="not_in_force", cited=[rule], parts=parts_naming(K7C), facts=[]), ALLOWED)
    check("6 a not-in-force answer naming the provision asked has every required node", "incomplete" not in categories(named), str(named))
    other = grader.grade_turn(turn, trace(outcome="not_in_force", cited=[rule], parts=parts_naming(K7), facts=[]), ALLOWED)
    check("6 naming another provision leaves the asked one missing", "incomplete" in categories(other), str(other))


def test_open_ended_fact_line_matches_facts_shown():
    """A fact with no lower end ("dưới 12 tuổi": low null, high 12) printed on its line is the same fact as recorded."""
    line = part("facts", "Độ tuổi nêu trong quy định: dưới 12 tuổi.", K7C)
    tr = trace(parts=answer_parts(extra=[line]), facts=[*trace()["facts_shown"], shown(None, 12, "tuổi", K7C, kind="age")])
    problems = graded(tr=tr)
    check("8 an open-ended age shown matches its fact line", not [p for p in problems if "lệch nhau" in p["detail"]], str(problems))


def test_required_and_forbidden_facts():
    problems = graded(turn=gold_turn(required_facts=["từ 4.000.000 đồng đến 6.000.000 đồng", "5 điểm"]))
    check("7 a required pair missing is incomplete", categories(problems) == ["incomplete"], str(problems))
    problems = graded(turn=gold_turn(forbidden_facts=["4 điểm"]))
    check("7 a forbidden pair present is wrong content", "wrong_content" in categories(problems), str(problems))
    problems = graded(turn=gold_turn(required_facts=["4 tháng"]))
    check("7 the right value in another unit does not count", "incomplete" in categories(problems), str(problems))


def test_date_grading():
    check("8 another date", "wrong_date" in categories(graded(tr=trace(as_of="2026-12-21"))))
    check("8 another kind of date", "wrong_date" in categories(graded(tr=trace(as_of_kind="question"))))
    no_line = [p for p in answer_parts() if p["kind"] != "as_of"]
    check("8 an answer that does not state its date", "wrong_date" in categories(graded(tr=trace(parts=no_line))))


def test_merged_text_needs_both_sources():
    node, statement = f"{D168}#D6.K3.h", f"{D238}#D19.K1"
    turn = gold_turn(required_nodes=[node, statement], allowed_nodes=[], required_facts=[], as_of="2026-09-01", ask_date="2026-09-01")
    computed = {
        "allowed_computed": [node, statement, f"{D168}#D6.K3", f"{D168}#D6"],
        "near_duplicates": [],
        "phrase_edits": {node: [statement]},
    }
    parts = [
        part("as_of", "Áp dụng tại ngày 01/09/2026 (ngày hỏi)."),
        part("claim", "Xe được kéo khi kéo nhau bị phạt.", node),
        part("quote", "> «h) … xe được kéo khi kéo nhau, trừ hành vi …»", node),
        part(
            "label",
            "Nguồn: điểm h khoản 3 Điều 6 Nghị định 168/2024/NĐ-CP, được sửa đổi bởi khoản 1 Điều 19 Nghị định 238/2026/NĐ-CP",
            node,
        ),
        part("fixed_note", "x"),
    ]
    problems = grader.grade_turn(turn, trace(cited=[node], parts=parts, facts=[], as_of="2026-09-01"), computed)
    check("9 a merged wording without its amending statement is a wrong source", "wrong_source" in categories(problems), str(problems))


def test_ask_back_and_refusal():
    turn = gold_turn(
        expected="ask_subject", required_nodes=[], allowed_nodes=[], required_facts=[], options=["xe ô tô", "xe mô tô, xe gắn máy"]
    )
    asked = trace(outcome="asked_back", cited=[], parts=[part("ask", "Anh/chị đi loại xe nào?")], facts=[], options=["xe ô tô"])
    check("10 an ask-back missing an option", "wrong_behaviour" in categories(grader.grade_turn(turn, asked, ALLOWED)))
    asked = trace(outcome="asked_back", cited=[], parts=[part("ask", "?")], facts=[], options=["xe ô tô", "xe mô tô, xe gắn máy", "xe đạp"])
    check("10 an ask-back with every option", grader.grade_turn(turn, asked, ALLOWED) == [], str(grader.grade_turn(turn, asked, ALLOWED)))
    refuse = gold_turn(expected="refuse", required_nodes=[], allowed_nodes=[], required_facts=[])
    cited = trace(outcome="refused", cited=[K7C], parts=[part("refusal", "x")], facts=[])
    check("10 a refusal that cites a node", "wrong_behaviour" in categories(grader.grade_turn(refuse, cited, ALLOWED)))


def row(qid="O-001", group=common.GROUP_PENALTIES, turns=None):
    return {"id": qid, "group": group, "part": "open", "tags": [], "turns": turns or [gold_turn()]}


def computed_for(rows, computed=ALLOWED):
    return {f"{r['id']}#{n}": computed for r in rows for n, _t in enumerate(r["turns"], 1)}


def run_of(*traces):
    return [{"answer": "x", "trace": t} for t in traces]


def test_multi_turn():
    asked = gold_turn(
        expected="ask_subject", required_nodes=[], allowed_nodes=[], required_facts=[], options=["xe ô tô", "xe mô tô, xe gắn máy"]
    )
    two = row(turns=[asked, gold_turn()])
    good_ask = trace(outcome="asked_back", cited=[], parts=[part("ask", "?")], facts=[], options=["xe ô tô", "xe mô tô, xe gắn máy"])
    result = grader.grade_question(two, [run_of(good_ask, trace(cited=[K7C]))], computed_for([two]))
    check("11 one wrong turn fails the conversation", not result["passed"], str(result))
    result = grader.grade_question(two, [run_of(good_ask, trace())], computed_for([two]))
    check("11 every turn right passes it", result["passed"], str(result))


def test_three_runs_all_must_pass():
    one = row()
    result = grader.grade_question(one, [run_of(trace()), run_of(trace(cited=[K7C])), run_of(trace())], computed_for([one]))
    check("12 two runs right and one wrong fails the question", not result["passed"])
    check("12 the result of each run is kept", [r["passed"] for r in result["runs"]] == [True, False, True], str(result["runs"]))


def test_exit_code_and_summary():
    rows = [row("O-001"), row("O-002", group=common.GROUP_COLLOQUIAL), row("O-003")]
    results = [
        grader.grade_question(rows[0], [run_of(trace())], computed_for(rows)),
        grader.grade_question(rows[1], [run_of(trace(cited=[K7C, K7, K13B, f"{D168}#D12.K3"]))], computed_for(rows)),
        grader.grade_question(rows[2], [run_of(trace(cited=[K7C, K7], as_of="2026-12-21"))], computed_for(rows)),
    ]
    summary = grader.summarize(results)
    check(
        "13 the totals by group add up",
        summary["by_group"][common.GROUP_PENALTIES] == {"questions": 2, "passed": 1}
        and summary["by_group"][common.GROUP_COLLOQUIAL] == {"questions": 1, "passed": 0},
        str(summary["by_group"]),
    )
    check(
        "13 the totals by error type add up",
        summary["by_category"]["wrong_source"] == 1
        and summary["by_category"]["incomplete"] == 1
        and summary["by_category"]["wrong_date"] == 1
        and set(summary["by_category"]) == set(grader.CATEGORIES),
        str(summary["by_category"]),
    )
    check("13 a failed question gives a non-zero exit", grader.exit_code(summary, queue=[], acceptance=False) != 0)
    check("13 every question right gives zero", grader.exit_code(grader.summarize(results[:1]), queue=[], acceptance=False) == 0)


def test_run_stamp():
    with tempfile.TemporaryDirectory() as folder:
        gold = pathlib.Path(folder) / "gold.jsonl"
        gold.write_text(json.dumps(row()) + "\n", encoding="utf-8")
        state = {"app_id": "app", "prompt_hash": "p" * 8}
        stamp = grader.stamp(state, gold, [row()], [trace()])
        wanted = {"model", "provider", "prompt_hash", "kb_revision", "synonym_version", "questions_sha256", "ask_dates", "run_at"}
        check(
            "14 the run stamp",
            wanted <= set(stamp)
            and stamp["model"] == "google/gemma-4-31b-it"
            and stamp["kb_revision"] == 7
            and stamp["questions_sha256"] == common.sha256_file(gold)
            and stamp["ask_dates"] == {"O-001": [DAY]},
            str(stamp),
        )


def test_approved_answers_and_review_queue():
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        store_path = folder / "approved-answers.jsonl"
        one = row()
        result = grader.grade_question(one, [run_of(trace())], computed_for([one]))
        store = grader.Store(store_path)
        first, queue = grader.review([result], store)
        check("15 a question never read passes and is listed for its first reading", result["passed"] and len(first) == 1 and queue == [])
        files = grader.write_review_files(first, queue, folder)
        check("15 the first-reading file is written", any(p.name.startswith("first-read") for p in files), str(files))
        check(
            "15 acceptance still exits 0 with only first readings",
            grader.exit_code(grader.summarize([result]), queue=queue, acceptance=True) == 0,
        )
        store.add("O-001", 1, "x", "Người duyệt", DAY)
        store.save()
        store = grader.Store(store_path)
        first, queue = grader.review([result], store)
        check("15 the same wording as an approved answer passes", first == [] and queue == [])
        other = grader.grade_question(one, [[{"answer": "một cách viết khác", "trace": trace()}]], computed_for([one]))
        first, queue = grader.review([other], store)
        check("15 a passing answer in other words waits for review", len(queue) == 1 and other["passed"])
        check(
            "15 acceptance exits non-zero while the queue is not empty",
            grader.exit_code(grader.summarize([other]), queue=queue, acceptance=True) != 0,
        )
        files = grader.write_review_files([], queue, folder)
        reviewed = next(p for p in files if p.name.startswith("review-queue"))
        import openpyxl

        book = openpyxl.load_workbook(reviewed)
        head = [c.value for c in book.active[1]]
        for r in range(2, book.active.max_row + 1):
            book.active.cell(r, head.index("Đúng/Sai") + 1).value = "Đúng"
        book.save(reviewed)
        grader.accept_queue(reviewed, store_path, "Người duyệt", DAY)
        first, queue = grader.review([other], grader.Store(store_path))
        check("15 once the queue is reviewed the answer passes", queue == [] and first == [], str(queue))


def sealed_file(folder):
    import openpyxl

    path = folder / "niem-phong.xlsx"
    sheet.sealed_template(path)
    book = openpyxl.load_workbook(path)
    ws = book["Câu niêm phong"]
    head = [c.value for c in ws[1]]
    values = {
        "Mã câu": "N-001",
        "Nhóm": common.GROUP_PENALTIES,
        "Lượt": 1,
        "Câu hỏi": "CÂU HỎI BÍ MẬT",
        "Ngày hỏi": DAY,
        "Hành vi mong đợi": "trả lời",
        "Mốc ngày áp dụng": DAY,
        "Loại mốc": "ngày hỏi",
        "Nguồn bắt buộc": "điểm c khoản 7 Điều 7 Nghị định 168/2024/NĐ-CP\nkhoản 7 Điều 7 Nghị định 168/2024/NĐ-CP",
        "Ý bắt buộc": "từ 4.000.000 đồng đến 6.000.000 đồng",
        "Ý cấm": "4 điểm",
        "Đáp án ngắn": "ĐÁP ÁN BÍ MẬT",
    }
    for column, value in values.items():
        ws.cell(3, head.index(column) + 1).value = value
    book.save(path)
    precheck = load("gold_precheck", "gold-precheck.py")
    with contextlib.redirect_stdout(io.StringIO()):
        precheck.main(["--sealed", str(path), "--trees", str(TREES), "--no-set-checks"])
    return path


class Fake:
    """The legal test app: answers every message with the trace it is given, keeping the users it was called with."""

    def __init__(self, user, traces):
        self.user, self.traces, self.calls = user, traces, []

    def turn(self, query, inputs, conversation_id):
        self.calls.append({"user": self.user, "query": query, "inputs": inputs})
        tr = self.traces(query, len(self.calls))
        return {"query": query, "status": 200, "seconds": 0.1, "answer": "trả lời", "message_id": "m", "conversation_id": "c", "trace": tr}


def run_main(argv, traces):
    made = []

    def factory(user):
        made.append(Fake(user, traces))
        return made[-1]

    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = grader.main(argv, client_factory=factory)
    return code, out.getvalue(), made


def test_sealed_mode_prints_no_question_text():
    with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as out:
        path = sealed_file(pathlib.Path(folder))
        live = trace(revision=TREES_REVISION)  # the revision the trees were exported from, as the app would report it
        code, output, _made = run_main(["--sealed", str(path), "--out", out, "--trees", str(TREES), "--repeat", "1"], lambda q, n: live)
        check("16 a sealed run with a wrong question fails", code == 1, output)
        check("16 the screen names the failed id and the error type", "N-001" in output and "wrong_content" in output, output)
        check("16 the screen holds no question or answer text", "BÍ MẬT" not in output and "4.000.000" not in output, output)
        check("16 the detailed results are in --out", any(pathlib.Path(out).glob("results-*.json")))
        code, output, _made = run_main(
            ["--sealed", str(path), "--out", str(TREES), "--trees", str(TREES), "--repeat", "1"], lambda q, n: live
        )
        check("16 --out inside the project is refused", code == 2, output)


def gold_file(folder, rows):
    gold = folder / "gold-open-draft.jsonl"
    gold.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    computed = {
        "format": 1,
        "gold": gold.name,
        "gold_sha256": common.sha256_file(gold),
        "dataset_id": "d",
        "kb_revision": 7,
        "turns": computed_for(rows),
    }
    (folder / "gold-open-computed.json").write_text(json.dumps(computed, ensure_ascii=False), encoding="utf-8")
    return gold


def test_acceptance_refuses_provisional_kb():
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        gold = gold_file(folder, [row()])
        code, output, _made = run_main(
            ["--gold", str(gold), "--out", str(folder), "--repeat", "1", "--acceptance"], lambda q, n: trace(provisional=True)
        )
        check("17 acceptance stops on a provisional knowledge base", code == 2 and "đăng tạm" in output, output)


def test_numbers_in_quote_and_understood_are_not_claims():
    extra = [
        part(
            "quote", "> «… tốc độ 50 km/h … nồng độ cồn 0,25 miligam/1 lít khí thở … từ 500.000 đồng đến 700.000 đồng đối với tổ chức»", K7
        )
    ]
    parts = [part("understood", "Tôi hiểu câu hỏi là: vượt đèn đỏ bị phạt 10 triệu đồng có đúng không?"), *answer_parts(extra=extra)]
    turn = gold_turn(forbidden_facts=["10 triệu đồng"])
    check(
        "18 numbers in quotations and in the restated question are not claims",
        graded(turn=turn, tr=trace(parts=parts)) == [],
        str(graded(turn=turn, tr=trace(parts=parts))),
    )
    bad = answer_parts(claim="Bị phạt 10 triệu đồng.")
    check("18 the same number in a claim is wrong content", "wrong_content" in categories(graded(turn=turn, tr=trace(parts=bad))))


def test_required_fact_found_in_quote():
    turn = gold_turn(required_facts=["35 km/h"])
    extra = [part("quote", "> «… điều khiển xe chạy quá tốc độ quy định trên 35 km/h …»", K7C)]
    check(
        "19 a required fact found only in a quotation of a required node",
        graded(turn=turn, tr=trace(parts=answer_parts(extra=extra))) == [],
    )
    check("19 a required fact found nowhere is incomplete", "incomplete" in categories(graded(turn=turn)))
    ranged = [part("quote", "> «… chạy quá tốc độ quy định từ 05 km/h đến dưới 35 km/h …»", K7C)]
    check(
        "19 the end of a range is not the single value",
        "incomplete" in categories(graded(turn=turn, tr=trace(parts=answer_parts(extra=ranged)))),
    )


def test_applies_to_matching():
    two = f"{D168}#D12.K3"
    turn = gold_turn(required_nodes=[two], allowed_nodes=[], required_facts=["từ 250.000 đồng đến 350.000 đồng, cá nhân"])
    computed = {"allowed_computed": [two, f"{D168}#D12"], "near_duplicates": [], "phrase_edits": {}}
    line = "Mức phạt tiền đối với cá nhân: từ 250.000 đồng đến 350.000 đồng; đối với tổ chức: từ 500.000 đồng đến 700.000 đồng."
    parts = [
        part("as_of", "Áp dụng tại ngày 20/12/2026."),
        part("claim", "Cá nhân bị phạt từ 250.000 đồng đến 350.000 đồng.", two),
        part("facts", line, two),
        part("quote", "> «3. Phạt tiền …»", two),
        part("fixed_note", "x"),
    ]
    right = [shown(250000, 350000, "đồng", two, "cá nhân"), shown(500000, 700000, "đồng", two, "tổ chức")]
    check(
        "20 the individuals' frame shown for individuals",
        grader.grade_turn(turn, trace(cited=[two], parts=parts, facts=right), computed) == [],
        str(grader.grade_turn(turn, trace(cited=[two], parts=parts, facts=right), computed)),
    )
    wrong = [shown(250000, 350000, "đồng", two, "tổ chức"), shown(500000, 700000, "đồng", two, "cá nhân")]
    check(
        "20 the same frame shown for organisations is incomplete",
        "incomplete" in categories(grader.grade_turn(turn, trace(cited=[two], parts=parts, facts=wrong), computed)),
    )
    turn = dict(turn, required_facts=[], forbidden_facts=["từ 500.000 đồng đến 700.000 đồng, cá nhân"])
    check(
        "20 a forbidden frame for individuals is not hit when shown for organisations",
        grader.grade_turn(turn, trace(cited=[two], parts=parts, facts=right), computed) == [],
    )


def test_claim_number_must_be_backed():
    bad = answer_parts(claim="Xe mô tô vượt đèn đỏ bị phạt tiền từ 4.000.000 đồng đến 6.000.000 đồng và bị tước giấy phép 3 tháng.")
    check("21 a claimed number neither shown nor quoted is wrong content", "wrong_content" in categories(graded(tr=trace(parts=bad))))


def test_fact_parts_match_facts_shown():
    extra = [part("facts", "Thời hạn tước quyền sử dụng: từ 10 tháng đến 12 tháng.", K7C)]
    check("22 a facts line the trace did not record", "wrong_content" in categories(graded(tr=trace(parts=answer_parts(extra=extra)))))
    facts = [shown(4000000, 6000000, "đồng", K7C), shown(4, 4, "điểm", K13B, kind="points"), shown(10, 12, "tháng", K7C, kind="suspension")]
    check("22 a recorded fact no facts line shows", "wrong_content" in categories(graded(tr=trace(facts=facts))))


def test_allowed_computed_is_used():
    check("23 a points clause added by the code is in the allowed set", graded() == [])
    near = trace(cited=[K7C, K7, K13B, f"{D168}#D6.K9.b"])
    near["cited"][-1]["via"] = {"relation": "reference", "from": K7C}
    check("23 a near-duplicate is a wrong subject whatever the relation", "wrong_subject" in categories(graded(tr=near)))
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        gold = gold_file(folder, [row()])
        code, output, _made = run_main(["--gold", str(gold), "--out", str(folder), "--repeat", "1"], lambda q, n: trace())
        check("23 a current computed file runs", code == 0, output)
        code, output, _made = run_main(["--gold", str(gold), "--out", str(folder), "--repeat", "1"], lambda q, n: trace(revision=8))
        check("23 a computed file of another revision stops the run", code == 2 and "gold-precheck" in output, output)
        gold.write_text(gold.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        code, output, _made = run_main(["--gold", str(gold), "--out", str(folder), "--repeat", "1"], lambda q, n: trace())
        check("23 a computed file of another set stops the run", code == 2 and "gold-precheck" in output, output)
        (folder / "gold-open-computed.json").unlink()
        code, output, _made = run_main(["--gold", str(gold), "--out", str(folder), "--repeat", "1"], lambda q, n: trace())
        check("23 no computed file stops the run", code == 2 and "gold-precheck" in output, output)


def test_required_notes():
    turn = gold_turn(required_notes=["image_not_ingested"])
    check("24 a required note missing is incomplete", "incomplete" in categories(graded(turn=turn)))
    noted = answer_parts(
        extra=[part("note", "Điều khoản này có hình; nội dung trong hình không được nạp vào kho.", K7C, "image_not_ingested")]
    )
    check("24 the required note present", graded(turn=turn, tr=trace(parts=noted)) == [])
    plain = [p for p in answer_parts() if p["kind"] != "fixed_note"]
    check("24 an answer without the fixed note is incomplete", "incomplete" in categories(graded(tr=trace(parts=plain))))


def test_sealed_runs_use_dedicated_user():
    with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as out:
        path = sealed_file(pathlib.Path(folder))
        _code, _output, made = run_main(["--sealed", str(path), "--out", out, "--trees", str(TREES), "--repeat", "1"], lambda q, n: trace())
        check("25 the sealed run asks as legal-sealed", made and all(c["user"] == "legal-sealed" for m in made for c in m.calls), str(made))
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        gold = gold_file(folder, [row()])
        _code, _output, made = run_main(["--gold", str(gold), "--out", str(folder), "--repeat", "1"], lambda q, n: trace())
        check("25 the open run asks as legal-eval", made and all(c["user"] == "legal-eval" for m in made for c in m.calls))
        check(
            "25 each turn sends its ask date and the waiting revision",
            made[0].calls[0]["inputs"] == {"ask_date": DAY, "kb_revision": "candidate"},
            str(made[0].calls[0]["inputs"]),
        )


TESTS = [value for name, value in list(globals().items()) if name.startswith("test_")]

if __name__ == "__main__":
    for test in TESTS:
        try:
            test()
        except Exception as exc:  # a broken check is a failed check
            check(test.__name__, False, f"{type(exc).__name__}: {exc}")
    print(f"{len(TESTS)} tests, {len(FAILED)} check(s) failed" if FAILED else f"{len(TESTS)} tests, all checks passed")
    sys.exit(1 if FAILED else 0)
