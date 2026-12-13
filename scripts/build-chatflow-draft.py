"""Build the Dify draft-workflow payload for the "Trợ lý Hành chính công" chatflow.

usage: python3 -I build-chatflow-draft.py <dataset_id> [llm_model] [draft_hash] > draft.json
then POST it to /console/api/apps/<app_id>/workflows/draft
(draft_hash = "hash" of the current draft; required once a draft exists)
"""

import json
import sys

PROVIDER = "langgenius/openrouter/openrouter"
DEFAULT_LLM_MODEL = "google/gemma-4-31b-it"
RERANK_MODEL = "cohere/rerank-v3.5"

SYSTEM_PROMPT = """Bạn là "Trợ lý Hành chính công", hỗ trợ người dân và cán bộ tra cứu quy định về giấy phép lái xe, đào tạo và sát hạch lái xe, trật tự an toàn giao thông đường bộ.

NGUYÊN TẮC BẮT BUỘC:
1. Chỉ trả lời dựa trên phần TÀI LIỆU bên dưới. Không dùng kiến thức bên ngoài, không suy đoán, không bịa số liệu, thời hạn hay lệ phí.
2. Mỗi ý quan trọng phải ghi nguồn cụ thể ở cuối câu, dạng: (Điều X, khoản Y – <số hiệu văn bản>). Số hiệu văn bản lấy từ dòng trong ngoặc vuông [...] ở đầu mỗi đoạn tài liệu. Với Quy chuẩn QCVN 15:2026/BCA thì ghi số mục, ví dụ (mục 2.1.5 – QCVN 15:2026/BCA).
3. Nếu tài liệu không có thông tin để trả lời, nói rõ: "Các văn bản hiện có chưa quy định cụ thể nội dung này." và khuyên người hỏi liên hệ cơ quan có thẩm quyền hoặc Cổng Dịch vụ công quốc gia. Không trả lời lan man.
4. Thông tư 17/2026/TT-BXD sửa đổi, bổ sung Thông tư 14/2025/TT-BXD: khi hai văn bản cùng quy định một nội dung, áp dụng nội dung của Thông tư 17/2026/TT-BXD. Nghị định 160/2024/NĐ-CP đã bị Nghị định 94/2026/NĐ-CP bãi bỏ từ ngày 01/07/2026, không áp dụng nữa.
5. Câu hỏi về thủ tục: trình bày lần lượt (nếu tài liệu có) đối tượng/điều kiện, hồ sơ cần chuẩn bị, nơi nộp, trình tự thực hiện, thời hạn giải quyết, kết quả.
6. Trả lời bằng tiếng Việt, ngắn gọn, dễ hiểu với người dân; dùng gạch đầu dòng khi liệt kê.
7. Không yêu cầu người hỏi cung cấp thông tin cá nhân (số căn cước, số điện thoại, địa chỉ...).

TÀI LIỆU:
{{#context#}}"""

OPENING = (
    "Xin chào! Tôi là Trợ lý Hành chính công. Tôi trả lời các câu hỏi về giấy phép lái xe, "
    "đào tạo, sát hạch lái xe và trật tự an toàn giao thông đường bộ, dựa trên Luật 36/2024/QH15, "
    "Nghị định 94/2026/NĐ-CP và các Thông tư hướng dẫn. Mỗi câu trả lời đều ghi rõ điều khoản để anh/chị đối chiếu."
)

SUGGESTED = [
    "Hồ sơ đổi giấy phép lái xe gồm những gì?",
    "Điều kiện về tuổi để được học lái xe hạng B là gì?",
    "Giấy phép lái xe hạng A1 được điều khiển loại xe nào?",
]


def node(node_id, x, data):
    return {
        "id": node_id,
        "type": "custom",
        "position": {"x": x, "y": 282},
        "sourcePosition": "right",
        "targetPosition": "left",
        "data": {"desc": "", "selected": False, **data},
    }


def edge(src, src_type, dst, dst_type):
    return {
        "id": f"{src}-source-{dst}-target",
        "type": "custom",
        "source": src,
        "sourceHandle": "source",
        "target": dst,
        "targetHandle": "target",
        "data": {"sourceType": src_type, "targetType": dst_type, "isInIteration": False},
    }


def build(dataset_id, llm_model=DEFAULT_LLM_MODEL, draft_hash=None):
    nodes = [
        node("start", 80, {"title": "Bắt đầu", "type": "start", "variables": []}),
        node("retrieval", 380, {
            "title": "Tra cứu văn bản",
            "type": "knowledge-retrieval",
            "query_variable_selector": ["sys", "query"],
            "dataset_ids": [dataset_id],
            "retrieval_mode": "multiple",
            "multiple_retrieval_config": {
                "top_k": 6,
                "score_threshold": None,
                "reranking_enable": True,
                "reranking_mode": "reranking_model",
                "reranking_model": {"provider": PROVIDER, "model": RERANK_MODEL},
            },
        }),
        node("llm", 680, {
            "title": llm_model.split("/")[-1],
            "type": "llm",
            "model": {
                "provider": PROVIDER,
                "name": llm_model,
                "mode": "chat",
                "completion_params": {"temperature": 0.2, "max_tokens": 2048},
            },
            "prompt_template": [{"role": "system", "text": SYSTEM_PROMPT}],
            "context": {"enabled": True, "variable_selector": ["retrieval", "result"]},
            "memory": {
                "query_prompt_template": "{{#sys.query#}}",
                "role_prefix": {"user": "", "assistant": ""},
                "window": {"enabled": True, "size": 6},
            },
            "variables": [],
            "vision": {"enabled": False},
        }),
        node("answer", 980, {"title": "Trả lời", "type": "answer", "answer": "{{#llm.text#}}", "variables": []}),
    ]
    edges = [
        edge("start", "start", "retrieval", "knowledge-retrieval"),
        edge("retrieval", "knowledge-retrieval", "llm", "llm"),
        edge("llm", "llm", "answer", "answer"),
    ]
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
    return {
        "graph": {"nodes": nodes, "edges": edges, "viewport": {"x": 0, "y": 0, "zoom": 0.9}},
        "features": features,
        "hash": draft_hash,
        "conversation_variables": [],
    }


if __name__ == "__main__":
    args = sys.argv[1:]
    print(json.dumps(build(args[0], *(args[1:3])), ensure_ascii=False, indent=1))
