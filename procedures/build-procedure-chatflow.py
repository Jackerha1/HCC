"""Build and deploy the "Trợ lý thủ tục giao thông" chatflow from the procedure tables in this folder.

usage (PyYAML needed, e.g. the HCC-BE parity environment):
  python build-procedure-chatflow.py draft  --dataset ID [--llm-model NAME]          print the draft payload
  DIFY_EMAIL=... DIFY_PASSWORD=... python build-procedure-chatflow.py deploy --dataset ID [--app ID] [--llm-model NAME]
                                         [--name NAME] [--base URL]               create or update the app, publish it
  DIFY_EMAIL=... DIFY_PASSWORD=... python build-procedure-chatflow.py api-key --app ID --out FILE [--base URL]

Flow: a code node matches the text of the menu buttons (so the menu works when the model does not) -> otherwise
an LLM node names the procedure (fail branch: the menu with the unit's details) -> a procedure goes to its
human-input form (3 questions as select fields, 2 actions) -> a code node reads the answer from the procedure's
table -> answer. "Tôi hỏi việc khác" and every other question go to the verified answer nodes of
../chatflow-verified (quote, verify, then answer), whose model nodes also fail over to the menu.
Every *.yaml here except don-vi.yaml is one procedure; don-vi.yaml holds the unit's details.
"""

import argparse
import importlib.util
import json
import pathlib
import sys
import uuid

import yaml

HERE = pathlib.Path(__file__).resolve().parent
VERIFIED_DIR = HERE.parent / "chatflow-verified"
APP_NAME = "Trợ lý thủ tục giao thông (thử nghiệm)"
APP_DESCRIPTION = ("Hướng dẫn thủ tục theo bảng soạn sẵn (bản nháp, chưa được cán bộ duyệt); câu hỏi khác trả lời "
                   "bằng chatflow kiểm chứng trích dẫn (gemma-4-31b-it)")
OPENING = (
    "Xin chào! Tôi là Trợ lý thủ tục giao thông. Tôi hướng dẫn hồ sơ và các bước làm 5 nhóm thủ tục: sang tên "
    "xe máy, đăng ký xe lần đầu, đổi hoặc cấp lại đăng ký xe và biển số, đổi hoặc cấp lại giấy phép lái xe, cấp "
    "giấy phép lái xe quốc tế. Tôi cũng trả lời câu hỏi về đăng ký xe, giấy phép lái xe dựa trên văn bản pháp luật, "
    "có ghi điều khoản để anh/chị đối chiếu.\n\nĐây là bản thử nghiệm nội bộ: anh/chị không nhập thông tin cá nhân "
    "thật."
)
SUGGESTED = [
    "Tôi mới mua lại xe máy cũ, cần sang tên thì phải làm gì?",
    "Tôi vừa mua xe máy mới, đăng ký xe thế nào?",
    "Hồ sơ đổi giấy phép lái xe gồm những gì?",
    "Cấp lại chứng nhận đăng ký xe mất bao lâu?",
]
FORM_TIMEOUT_DAYS = 1


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


verified = load(VERIFIED_DIR / "build-verified-chatflow.py")
Graph, code_node, condition, llm = verified.Graph, verified.code_node, verified.condition, verified.llm


def procedures():
    """The procedure tables in their menu order (`thu_tu`)."""
    procs = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in HERE.glob("*.yaml") if p.name != "don-vi.yaml"]
    return sorted(procs, key=lambda p: (p.get("thu_tu", 99), p["ma"]))


def unit():
    return yaml.safe_load((HERE / "don-vi.yaml").read_text(encoding="utf-8"))


def node_key(proc):
    """A procedure's code as it may appear in node ids and variable references ([a-zA-Z0-9_])."""
    return proc["ma"].replace("-", "_")


def source(name):
    return (HERE / "code-nodes" / name).read_text(encoding="utf-8")


def literal(name, value):
    text = json.dumps(value, ensure_ascii=False)
    assert "'''" not in text
    return f"import json\n{name} = json.loads(r'''{text}''')\n\n"


def quick_match_code(procs):
    norm = {}
    exec(source("quick-match.py"), norm)
    return literal("MENU", {norm["norm"](p["cau_menu"]): p["ma"] for p in procs}) + source("quick-match.py")


def pick_code(procs):
    return literal("LABELS", [p["ma"] for p in procs]) + source("pick-procedure.py")


def lookup_code(proc, unit_data):
    fields = [q["ma"] for q in proc["form"]["cau_hoi"]]
    main = (f"\n\ndef main({', '.join(f'{f}: str = None' for f in fields)}) -> dict:\n"
            f"    return {{\"answer\": render(DATA, UNIT, {{{', '.join(f'{f!r}: {f}' for f in fields)}}})}}\n")
    return literal("DATA", proc) + literal("UNIT", unit_data) + source("render-procedure.py") + main


def classify_prompt(procs):
    lines = "\n".join(f"- {p['ma']}: {' '.join(p['nhan_dien'].split())}" for p in procs)
    return (HERE / "prompts" / "classify-system.txt").read_text(encoding="utf-8").strip().replace("{procedures}", lines)


def menu_answer(procs, unit_data):
    buttons = "\n\n".join(f'<button data-variant="primary" data-message="{p["cau_menu"]}">{p["ten"]}</button>'
                          for p in procs)
    return ("Xin lỗi, hệ thống trả lời tự động đang gặp sự cố nên tôi chưa trả lời được câu hỏi này. Anh/chị chọn "
            f"một thủ tục dưới đây để xem hướng dẫn:\n\n{buttons}\n\nHoặc liên hệ trực tiếp:\n\n"
            f"- Đơn vị: {unit_data['ten']}\n- Địa chỉ: {unit_data['dia_chi']}\n- Điện thoại: {unit_data['dien_thoai']}\n"
            f"- Giờ làm việc: {unit_data['gio_lam_viec']}")


def form_content(proc):
    parts = [" ".join(proc["form"]["gioi_thieu"].split())]
    for i, q in enumerate(proc["form"]["cau_hoi"], 1):
        parts.append(f"**{i}. {q['hoi']}**\n\n{{{{#$output.{q['ma']}#}}}}")
    return "\n\n".join(parts)


def human_input(g, proc, x, y):
    key = node_key(proc)
    inputs = [{"type": "select", "output_variable_name": q["ma"],
               "option_source": {"type": "constant", "value": [o["nhan"] for o in q["lua_chon"]], "selector": []}}
              for q in proc["form"]["cau_hoi"]]
    actions = [{"id": a["ma"], "title": a["nhan"], "button_style": a["kieu"]} for a in proc["form"]["hanh_dong"]]
    method = {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"hcc-procedure/{proc['ma']}/webapp")), "type": "webapp",
              "enabled": True}
    g.node(f"hi_{key}", "human-input", proc["form"]["tieu_de"], x, y, version="1", form_content=form_content(proc),
           inputs=inputs, user_actions=actions, delivery_methods=[method], timeout=FORM_TIMEOUT_DAYS, timeout_unit="day")


def route(g, node_id, title, x, y, selector, procs):
    g.node(node_id, "if-else", title, x, y, cases=[{
        "case_id": node_key(p), "id": node_key(p), "logical_operator": "and",
        "conditions": [condition(f"{node_id}-{node_key(p)}", selector, "is", p["ma"], "string")]} for p in procs])


def build(dataset_id, draft_hash=None):
    procs, unit_data = procedures(), unit()
    g = Graph()
    g.node("start", "start", "Bắt đầu", 0, variables=[])
    code_node(g, "quick", "Câu của nút menu?", 250, quick_match_code(procs), [("query", ["sys", "query"])],
              {"thu_tuc": "string"})
    route(g, "route_quick", "Mở thủ tục theo nút", 500, 300, ["quick", "thu_tuc"], procs)
    g.node("classify", "llm", "Nhận diện thủ tục", 750, 450, model=llm(32), error_strategy="fail-branch",
           prompt_template=[{"id": "classify-system", "role": "system", "text": classify_prompt(procs)},
                            {"id": "classify-user", "role": "user", "text": "Câu hỏi: {{#sys.query#}}\nNhãn:"}],
           context={"enabled": False, "variable_selector": []}, vision={"enabled": False}, variables=[])
    code_node(g, "pick", "Đọc nhãn thủ tục", 1000, pick_code(procs), [("text", ["classify", "text"])],
              {"thu_tuc": "string"}, y=450)
    route(g, "route", "Thủ tục nào?", 1250, 450, ["pick", "thu_tuc"], procs)
    g.node("menu", "answer", "Menu dự phòng", 1000, 750, answer=menu_answer(procs, unit_data), variables=[])

    entry = verified.add_verified(g, dataset_id, dx=1300, dy=900, fail_target="menu")
    g.edge("start", "quick")
    g.edge("quick", "route_quick")
    g.edge("route_quick", "classify", "false")
    g.edge("classify", "pick")
    g.edge("classify", "menu", "fail-branch")
    g.edge("pick", "route")
    g.edge("route", entry, "false")
    for i, proc in enumerate(procs):
        key, y = node_key(proc), 150 + 300 * i
        human_input(g, proc, 1600, y)
        code_node(g, f"lookup_{key}", f"Tra bảng {proc['ten'].lower()}", 1900,
                  lookup_code(proc, unit_data), [(q["ma"], [f"hi_{key}", q["ma"]]) for q in proc["form"]["cau_hoi"]],
                  {"answer": "string"}, y=y)
        g.node(f"answer_{key}", "answer", f"Hồ sơ {proc['ten'].lower()}", 2200, y, answer=f"{{{{#lookup_{key}.answer#}}}}",
               variables=[])
        g.node(f"late_{key}", "answer", "Biểu mẫu hết hạn", 1900, y + 150, variables=[],
               answer=("Biểu mẫu chọn trường hợp đã hết hạn. Anh/chị bấm nút dưới đây để bắt đầu lại.\n\n"
                       f'<button data-variant="primary" data-message="{proc["cau_menu"]}">{proc["ten"]}</button>'))
        g.edge("route_quick", f"hi_{key}", key)
        g.edge("route", f"hi_{key}", key)
        g.edge(f"hi_{key}", f"lookup_{key}", "xem_ho_so")
        g.edge(f"hi_{key}", entry, "hoi_khac")
        g.edge(f"hi_{key}", f"late_{key}", "__timeout")
        g.edge(f"lookup_{key}", f"answer_{key}")

    features = {
        "opening_statement": OPENING,
        "suggested_questions": SUGGESTED,
        "suggested_questions_after_answer": {"enabled": False},
        "retriever_resource": {"enabled": True},
        "file_upload": {"enabled": False},
        "sensitive_word_avoidance": {"enabled": False},
        "speech_to_text": {"enabled": False},
        "text_to_speech": {"enabled": False, "language": "", "voice": ""},
    }
    return {"graph": {"nodes": g.nodes, "edges": g.edges, "viewport": {"x": 0, "y": 0, "zoom": 0.5}},
            "features": features, "hash": draft_hash, "conversation_variables": []}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["draft", "deploy", "api-key"])
    ap.add_argument("--dataset")
    ap.add_argument("--app")
    ap.add_argument("--out")
    ap.add_argument("--name", default=APP_NAME)
    ap.add_argument("--llm-model", help="model of every LLM node (a wrong name tests the fail branches)")
    ap.add_argument("--base", default="http://localhost")
    args = ap.parse_args()
    if args.llm_model:
        verified.LLM_MODEL = args.llm_model
    if args.step == "draft":
        print(json.dumps(build(args.dataset), ensure_ascii=False, indent=1))
        return
    deploy = load(VERIFIED_DIR / "deploy-verified-chatflow.py")
    c = deploy.Console(args.base)
    c.login()
    if args.step == "deploy":
        print(deploy.deploy(c, args.dataset, args.app, name=args.name, icon="🛵", description=APP_DESCRIPTION, build=build))
    else:
        deploy.api_key(c, args.app, args.out)


if __name__ == "__main__":
    sys.exit(main())
