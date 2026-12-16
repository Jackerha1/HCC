"""Build the draft payload of the legal chatflow of the test app (state.json names the test knowledge base).

usage: python3 -I build-legal-chatflow.py > draft.json      (deploy-legal-chatflow.py posts it)
       python3 -I build-legal-chatflow.py --update-hash     (write the hash of prompts/ into state.json)

Flow: understanding (the model rewrites the question; it keeps the conversation) -> legal.search in HCC-BE -> branch on
its status: found -> the model drafts claims citing evidence numbers -> legal.verify -> [the model judge, only when
state.json enables it] -> legal.finalize -> answer; ask_subject -> the ask-back with buttons; not_in_force and nothing ->
the answer the code wrote. No code node: every check runs in HCC-BE. A failure after the search answers with the
quotations alone (legal.finalize without a check); a failure before it says the system failed and guesses nothing.
"""

import hashlib
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROMPTS = HERE / "prompts"
STATE = HERE / "state.json"
PROVIDER = "langgenius/openrouter/openrouter"
LLM_MODEL = "google/gemma-4-31b-it"
PROTECTED_DATASETS = {"c996d17c-dbf7-47ee-a316-49932bba2ca3"}
UNREADABLE_JUDGE = "không có kết quả chấm"  # not JSON: finalize shows every claim as its quotation alone
OPENING = (
    "Xin chào! Tôi là trợ lý tra cứu pháp luật giao thông (bản thử). Tôi trả lời dựa trên Nghị định 168/2024/NĐ-CP, "
    "Nghị định 238/2026/NĐ-CP và Thông tư 108/2026/TT-BCA. Mỗi câu trả lời đều trích nguyên văn, ghi rõ điểm, khoản, Điều "
    "và mốc ngày áp dụng để anh/chị đối chiếu."
)
SUGGESTED = [
    "Xe máy vượt đèn đỏ bị phạt bao nhiêu?",
    "Lạng lách, đánh võng bị tước giấy phép lái xe bao lâu?",
    "Sát hạch lý thuyết được thực hiện như thế nào?",
]


def text(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8").strip()


def prompt_hash(folder: pathlib.Path = PROMPTS) -> str:
    digest = hashlib.sha256()
    for path in sorted(folder.glob("*.txt")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def load_state() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8"))


class Graph:
    def __init__(self):
        self.nodes, self.edges, self.types = [], [], {}

    def node(self, node_id, node_type, title, x, y=300, **data):
        self.types[node_id] = node_type
        self.nodes.append({
            "id": node_id, "type": "custom", "position": {"x": x, "y": y}, "sourcePosition": "right", "targetPosition": "left",
            "data": {"type": node_type, "title": title, "desc": "", "selected": False, **data},
        })

    def edge(self, src, dst, handle="source"):
        self.edges.append({
            "id": f"{src}-{handle}-{dst}-target", "type": "custom", "source": src, "sourceHandle": handle, "target": dst,
            "targetHandle": "target", "data": {"sourceType": self.types[src], "targetType": self.types[dst], "isInIteration": False},
        })


def llm(max_tokens: int) -> dict:
    return {"provider": PROVIDER, "name": LLM_MODEL, "mode": "chat", "completion_params": {"temperature": 0, "max_tokens": max_tokens}}


def mixed(value: str) -> dict:
    return {"type": "mixed", "value": value}


def legal_tool(g, node_id, title, x, y, tool_name, label, parameters):
    g.node(node_id, "tool", title, x, y, provider_type="builtin", provider_id="legal", provider_name="legal", tool_name=tool_name,
           tool_label=label, tool_configurations={}, tool_parameters={k: mixed(v) for k, v in parameters.items()},
           error_strategy="fail-branch")


def model_node(g, node_id, title, x, y, max_tokens, prompts, memory=None):
    data = {"model": llm(max_tokens), "prompt_template": prompts, "context": {"enabled": False, "variable_selector": []},
            "vision": {"enabled": False}, "variables": [], "error_strategy": "fail-branch"}
    if memory:
        data["memory"] = memory
    g.node(node_id, "llm", title, x, y, **data)


def condition(cid, value):
    return {"id": cid, "varType": "string", "variable_selector": ["search", "status"], "comparison_operator": "is", "value": value}


def build(state: dict, draft_hash=None) -> dict:
    dataset_id = state["dataset_id"]
    if dataset_id in PROTECTED_DATASETS:
        raise SystemExit("refused: the chatflow is built only on the test knowledge base")
    with_judge = bool(state.get("with_judge"))
    g = Graph()
    g.node("start", "start", "Bắt đầu", 0, variables=[
        {"variable": "ask_date", "label": "Ngày hỏi giả lập", "type": "text-input", "required": False, "hide": True, "default": "",
         "max_length": 10, "options": []},
        {"variable": "kb_revision", "label": "Phiên bản kho", "type": "select", "required": False, "hide": True, "default": "live",
         "options": ["live", "candidate"]},
    ])
    model_node(g, "understand", "Hiểu câu hỏi", 300, 300, 512,
               [{"id": "understand-system", "role": "system", "text": text("understand.txt")}],
               memory={"query_prompt_template": "{{#sys.query#}}", "role_prefix": {"user": "", "assistant": ""},
                       "window": {"enabled": True, "size": 6}})
    legal_tool(g, "search", "Tìm căn cứ", 600, 300, "search", "Tìm căn cứ pháp lý", {
        "dataset_id": dataset_id, "question": "{{#sys.query#}}", "understanding": "{{#understand.text#}}",
        "ask_date": "{{#start.ask_date#}}", "revision": "{{#start.kb_revision#}}", "run_id": "{{#sys.workflow_run_id#}}",
        "conversation_id": "{{#sys.conversation_id#}}",
    })
    g.node("route", "if-else", "Rẽ nhánh theo kết quả tìm", 900, cases=[
        {"case_id": value, "id": value, "logical_operator": "and", "conditions": [condition(f"status-{value}", value)]}
        for value in ("found", "ask_subject", "not_in_force")
    ])
    model_node(g, "compose", "Soạn ý", 1200, 120, 1536, [
        {"id": "compose-system", "role": "system", "text": text("compose.txt")},
        {"id": "compose-user", "role": "user", "text": text("compose-user.txt")},
    ])
    legal_tool(g, "verify", "Kiểm chứng bản nháp", 1500, 120, "verify", "Kiểm chứng bản nháp",
               {"trace_id": "{{#search.trace_id#}}", "draft": "{{#compose.text#}}"})
    x = 1800
    if with_judge:
        model_node(g, "judge", "Chấm", x, 120, 512, [
            {"id": "judge-system", "role": "system", "text": text("judge.txt")},
            {"id": "judge-user", "role": "user", "text": "{{#verify.claims_for_judge#}}"},
        ])
        x += 300
    legal_tool(g, "finalize", "Chốt câu trả lời", x, 120, "finalize", "Chốt câu trả lời",
               {"trace_id": "{{#search.trace_id#}}", "judge": "{{#judge.text#}}" if with_judge else ""})
    g.node("answer", "answer", "Trả lời", x + 300, 120, answer="{{#finalize.final#}}", variables=[])
    g.node("ask", "answer", "Hỏi lại", 1200, 320, answer="{{#search.ask_markdown#}}", variables=[])
    g.node("not_in_force", "answer", "Chưa hoặc hết hiệu lực", 1200, 480, answer="{{#search.direct_answer#}}", variables=[])
    g.node("refuse", "answer", "Không tìm thấy", 1200, 640, answer="{{#search.direct_answer#}}", variables=[])
    legal_tool(g, "finalize_fallback", "Trả lời bằng câu trích", x, 800, "finalize", "Chốt câu trả lời",
               {"trace_id": "{{#search.trace_id#}}", "judge": UNREADABLE_JUDGE})
    g.node("answer_fallback", "answer", "Trả lời bằng câu trích", x + 300, 800, answer="{{#finalize_fallback.final#}}", variables=[])
    g.node("error", "answer", "Hệ thống lỗi", x + 300, 1000, answer=text("model-failure.txt"), variables=[])

    for a, b in [("start", "understand"), ("understand", "search"), ("search", "route"), ("compose", "verify")]:
        g.edge(a, b)
    g.edge("route", "compose", "found")
    g.edge("route", "ask", "ask_subject")
    g.edge("route", "not_in_force", "not_in_force")
    g.edge("route", "refuse", "false")
    if with_judge:
        g.edge("verify", "judge")
        g.edge("judge", "finalize")
    else:
        g.edge("verify", "finalize")
    g.edge("finalize", "answer")
    g.edge("finalize_fallback", "answer_fallback")
    for node_id in ("understand", "search"):
        g.edge(node_id, "error", "fail-branch")
    for node_id in ("compose", "verify", *(["judge"] if with_judge else []), "finalize"):
        g.edge(node_id, "finalize_fallback", "fail-branch")
    g.edge("finalize_fallback", "error", "fail-branch")

    features = {
        "opening_statement": OPENING,
        "suggested_questions": SUGGESTED,
        "suggested_questions_after_answer": {"enabled": False},
        "retriever_resource": {"enabled": False},
        "file_upload": {"enabled": False},
        "sensitive_word_avoidance": {"enabled": False},
        "speech_to_text": {"enabled": False},
        "text_to_speech": {"enabled": False, "language": "", "voice": ""},
    }
    return {"graph": {"nodes": g.nodes, "edges": g.edges, "viewport": {"x": 0, "y": 0, "zoom": 0.6}}, "features": features,
            "hash": draft_hash, "conversation_variables": []}


if __name__ == "__main__":
    if sys.argv[1:] == ["--update-hash"]:
        state = load_state()
        state["prompt_hash"] = prompt_hash()
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(state["prompt_hash"])
    else:
        print(json.dumps(build(load_state()), ensure_ascii=False, indent=1))
