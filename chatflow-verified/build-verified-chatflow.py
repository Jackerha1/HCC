"""Build the draft payload of the "quote, verify, then answer" chatflow for Hành chính công.

usage: python3 -I build-verified-chatflow.py <dataset_id> [draft_hash] > draft.json
then POST it to /console/api/apps/<app_id>/workflows/draft (deploy-verified-chatflow.py does this).

Flow: follow-up rewrite (only from the 2nd turn) -> knowledge retrieval -> second retrieval limited to the
amending documents when retrieved articles are amended (code-nodes/shared-amendments.py) -> Gemma copies verbatim quotes ->
code keeps only quotes found in the retrieved text and computes their citations -> Gemma answers from
those quotes -> code rejects answers carrying numbers that are not in the quotes.
The documents in the knowledge base are not changed.
add_verified() adds these nodes to another graph (the procedure assistant uses them for free questions).
"""

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
PROVIDER = "langgenius/openrouter/openrouter"
LLM_MODEL = "google/gemma-4-31b-it"
RERANK = {"provider": PROVIDER, "model": "cohere/rerank-v3.5"}
OPENING = (
    "Xin chào! Tôi là Trợ lý Hành chính công. Tôi trả lời các câu hỏi về giấy phép lái xe, "
    "đào tạo, sát hạch lái xe, đăng ký xe, biển số xe và trật tự an toàn giao thông đường bộ, dựa trên "
    "Luật 36/2024/QH15, Nghị định 94/2026/NĐ-CP và các Thông tư hướng dẫn. Mỗi câu trả lời đều trích "
    "nguyên văn và ghi rõ điều khoản để anh/chị đối chiếu."
)
SUGGESTED = [
    "Hồ sơ đổi giấy phép lái xe gồm những gì?",
    "Bao nhiêu tuổi thì được cấp giấy phép lái xe hạng B?",
    "Giấy phép lái xe hạng A1 được điều khiển loại xe nào?",
]


def text(name):
    return (HERE / "prompts" / name).read_text(encoding="utf-8").strip()


def amending_documents():
    """The numbers of the amending documents listed in the shared amendment table."""
    ns = {}
    exec((HERE / "code-nodes" / "shared-amendments.py").read_text(encoding="utf-8"), ns)
    return sorted(ns["AMENDING"])


def code(name, shared=True):
    src = (HERE / "code-nodes" / name).read_text(encoding="utf-8")
    if shared:
        src = (HERE / "code-nodes" / "shared-amendments.py").read_text(encoding="utf-8") + "\n\n" + src
    return src


class Graph:
    """Nodes and edges of a draft. Positions are shifted by (dx, dy), so a part of a graph can be laid out on its own."""

    def __init__(self):
        self.nodes, self.edges, self.types = [], [], {}
        self.dx, self.dy = 0, 0

    def node(self, node_id, node_type, title, x, y=300, **data):
        self.types[node_id] = node_type
        self.nodes.append({
            "id": node_id, "type": "custom", "position": {"x": x + self.dx, "y": y + self.dy},
            "sourcePosition": "right", "targetPosition": "left",
            "data": {"type": node_type, "title": title, "desc": "", "selected": False, **data},
        })

    def edge(self, src, dst, handle="source"):
        self.edges.append({
            "id": f"{src}-{handle}-{dst}-target", "type": "custom", "source": src, "sourceHandle": handle,
            "target": dst, "targetHandle": "target",
            "data": {"sourceType": self.types[src], "targetType": self.types[dst], "isInIteration": False},
        })


def llm(max_tokens):
    return {"provider": PROVIDER, "name": LLM_MODEL, "mode": "chat",
            "completion_params": {"temperature": 0, "max_tokens": max_tokens}}


def code_node(g, node_id, title, x, src, variables, outputs, y=300):
    g.node(node_id, "code", title, x, y, code_language="python3", code=src,
           variables=[{"variable": v, "value_selector": sel} for v, sel in variables],
           outputs={k: {"type": t, "children": None} for k, t in outputs.items()})


def condition(cid, selector, op, value, var_type):
    return {"id": cid, "varType": var_type, "variable_selector": selector, "comparison_operator": op, "value": value}


def retrieval(dataset_id, query_selector, top_k, metadata_conditions=None):
    data = {
        "query_variable_selector": query_selector,
        "dataset_ids": [dataset_id],
        "retrieval_mode": "multiple",
        "multiple_retrieval_config": {"top_k": top_k, "score_threshold": None, "reranking_enable": True,
                                      "reranking_mode": "reranking_model", "reranking_model": RERANK},
        "metadata_filtering_mode": "manual" if metadata_conditions else "disabled",
    }
    if metadata_conditions:
        data["metadata_filtering_conditions"] = {"logical_operator": "and", "conditions": metadata_conditions}
    return data


def add_verified(g, dataset_id, dx=0, dy=0, fail_target=None):
    """Add the verified answer nodes to g, laid out from (300 + dx, 300 + dy); returns the id of the node to enter
    by. With fail_target, each model node gets a fail branch to that node (Dify's error handling of LLM nodes)."""
    g.dx, g.dy = dx, dy
    model_nodes = []

    def model_node(node_id, *args, **data):
        if fail_target:
            data["error_strategy"] = "fail-branch"
            model_nodes.append(node_id)
        g.node(node_id, "llm", *args, **data)

    g.node("is_followup", "if-else", "Câu hỏi nối tiếp?", 300, cases=[{
        "case_id": "true", "id": "true", "logical_operator": "and",
        "conditions": [condition("followup", ["sys", "dialogue_count"], ">", "1", "number")]}])
    model_node("rewrite", "Viết lại câu hỏi", 600, 160, model=llm(256),
               prompt_template=[{"id": "rewrite-system", "role": "system", "text": text("rewrite-system.txt")}],
               memory={"query_prompt_template": "{{#sys.query#}}", "role_prefix": {"user": "", "assistant": ""},
                       "window": {"enabled": True, "size": 6}},
               context={"enabled": False, "variable_selector": []}, vision={"enabled": False}, variables=[])
    g.node("query_agg", "variable-aggregator", "Câu hỏi đầy đủ", 900, output_type="string",
           variables=[["rewrite", "text"], ["sys", "query"]])
    g.node("retrieve", "knowledge-retrieval", "Tra cứu văn bản", 1200,
           **retrieval(dataset_id, ["query_agg", "output"], 6))
    code_node(g, "plan", "Dò điều khoản bị sửa đổi", 1500, code("plan-amendments.py"),
              [("result", ["retrieve", "result"]), ("question", ["query_agg", "output"])],
              {"amend_query": "string", "need_amend": "number"})
    g.node("retrieve_amend", "knowledge-retrieval", "Tra cứu văn bản sửa đổi", 1800,
           **retrieval(dataset_id, ["plan", "amend_query"], 3, [
               {"id": "so-hieu-sua-doi", "name": "so_hieu", "comparison_operator": "in", "value": amending_documents()}]))
    code_node(g, "prepare", "Đánh số đoạn văn bản", 2100, code("prepare-context.py"),
              [("main_result", ["retrieve", "result"]), ("amend_result", ["retrieve_amend", "result"]),
               ("need_amend", ["plan", "need_amend"])],
              {"context": "string", "blocks": "string", "block_count": "number"})
    model_node("extract", "Trích nguyên văn", 2400, model=llm(2048),
               prompt_template=[{"id": "extract-system", "role": "system", "text": text("extract-system.txt")},
                                {"id": "extract-user", "role": "user", "text": text("extract-user.txt")}],
               context={"enabled": False, "variable_selector": []}, vision={"enabled": False}, variables=[])
    code_node(g, "verify", "Kiểm chứng trích dẫn", 2700, code("verify-quotes.py"),
              [("llm_text", ["extract", "text"]), ("blocks", ["prepare", "blocks"])],
              {"evidence": "string", "fallback": "string", "count": "number", "labels": "string"})
    g.node("has_evidence", "if-else", "Có trích dẫn hợp lệ?", 3000, cases=[{
        "case_id": "true", "id": "true", "logical_operator": "and",
        "conditions": [condition("has-evidence", ["verify", "count"], ">", "0", "number")]}])
    model_node("compose", "Viết câu trả lời", 3300, 160, model=llm(1536),
               prompt_template=[{"id": "answer-system", "role": "system", "text": text("answer-system.txt")},
                                {"id": "answer-user", "role": "user", "text": text("answer-user.txt")}],
               context={"enabled": False, "variable_selector": []}, vision={"enabled": False}, variables=[])
    code_node(g, "check", "Kiểm tra số liệu và trích dẫn", 3600, code("check-answer.py", shared=False),
              [("answer", ["compose", "text"]), ("evidence", ["verify", "evidence"]),
               ("question", ["query_agg", "output"]), ("fallback", ["verify", "fallback"]),
               ("labels", ["verify", "labels"])],
              {"final": "string", "used_fallback": "number", "unknown_numbers": "string", "wrong_citations": "string"},
              y=160)
    g.node("answer", "answer", "Trả lời", 3900, 160, answer="{{#check.final#}}", variables=[])
    g.node("refuse", "answer", "Chưa có quy định", 3300, 440, answer=text("refusal.txt"), variables=[])
    g.dx, g.dy = 0, 0

    g.edge("is_followup", "rewrite", "true")
    g.edge("is_followup", "query_agg", "false")
    g.edge("rewrite", "query_agg")
    for a, b in [("query_agg", "retrieve"), ("retrieve", "plan"), ("plan", "retrieve_amend"),
                 ("retrieve_amend", "prepare"), ("prepare", "extract"), ("extract", "verify"),
                 ("verify", "has_evidence")]:
        g.edge(a, b)
    g.edge("has_evidence", "compose", "true")
    g.edge("has_evidence", "refuse", "false")
    g.edge("compose", "check")
    g.edge("check", "answer")
    for node_id in model_nodes:
        g.edge(node_id, fail_target, "fail-branch")
    return "is_followup"


def build(dataset_id, draft_hash=None):
    g = Graph()
    g.node("start", "start", "Bắt đầu", 0, variables=[])
    g.edge("start", add_verified(g, dataset_id))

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
    return {"graph": {"nodes": g.nodes, "edges": g.edges, "viewport": {"x": 0, "y": 0, "zoom": 0.6}},
            "features": features, "hash": draft_hash, "conversation_variables": []}


if __name__ == "__main__":
    args = sys.argv[1:]
    print(json.dumps(build(args[0], args[1] if len(args) > 1 else None), ensure_ascii=False, indent=1))
