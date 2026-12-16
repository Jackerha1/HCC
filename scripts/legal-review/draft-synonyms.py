"""Write the inputter's (AI's) draft of the test knowledge base's synonym table to legal-sources/synonyms.csv.

    uv run python scripts/legal-review/draft-synonyms.py

Every legal term of every row must occur word for word in a node of an act published in the test knowledge base (read
through the pilot's Django shell); the script stops without writing when one does not, so the draft never widens a
search with words the acts do not use. The "Ghi chú" column says where each term was found. Rows the AI is not sure of
are written switched off ("Bật" = Không) with the reason, for the legal expert to decide. The reviewer's columns
("Đúng/Sai/Sửa", "Giá trị sửa") are left empty.
"""

import csv
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
OUT = HERE / "legal-sources" / "synonyms.csv"
STATE = HERE / "chatflow-legal" / "state.json"
COLUMNS = ["Cụm nói thường ngày", "Từ ngữ pháp lý", "Nhận cả không dấu", "Bật", "Đúng/Sai/Sửa", "Giá trị sửa", "Ghi chú"]
CLASSES = ("A1", "A", "B1", "B", "C1", "C", "D1", "D2", "D", "BE", "C1E", "CE", "D1E", "D2E", "DE")
ACCENT_FREE, OFF = "accent_free", "off"

# (everyday phrase, legal terms, options, why); terms must be in the acts verbatim
DRAFT: list[tuple[str, list[str], tuple[str, ...], str]] = [
    ("bằng lái", ["giấy phép lái xe"], (ACCENT_FREE,), ""),
    *[(f"bằng {c}", ["giấy phép lái xe", f"hạng {c}"], (ACCENT_FREE,), "") for c in CLASSES if c != "D1E"],
    ("bằng D1E", ["giấy phép lái xe", "D1E"], (ACCENT_FREE,), "các văn bản chỉ viết D1E trong danh sách hạng, không có «hạng D1E»"),
    ("bằng lái quốc tế", ["giấy phép lái xe quốc tế"], (ACCENT_FREE,), ""),
    ("bằng quốc tế", ["giấy phép lái xe quốc tế"], (ACCENT_FREE,), ""),
    ("xe máy", ["xe mô tô", "xe gắn máy"], (ACCENT_FREE,), ""),
    (
        "xe máy chuyên dùng",
        ["xe máy chuyên dùng"],
        (ACCENT_FREE,),
        "chặn dòng «xe máy» (cả khi gõ không dấu): xe máy chuyên dùng là loại xe khác",
    ),
    (
        "xe máy điện",
        ["xe gắn máy"],
        (OFF,),
        "AI tắt: kho không có chữ «xe máy điện»; xe này là xe gắn máy hay xe mô tô tùy vận tốc và công suất theo luật ngoài kho",
    ),
    ("xe đạp điện", ["xe đạp máy"], (OFF,), "AI tắt: kho không có chữ «xe đạp điện»; cần người am hiểu pháp luật xác nhận là xe đạp máy"),
    ("xe điện bốn bánh", ["xe chở người bốn bánh có gắn động cơ"], (), "xe điện chở khách du lịch"),
    ("xe khách", ["xe ô tô chở hành khách"], (ACCENT_FREE,), ""),
    ("xe tải", ["xe ô tô tải"], (ACCENT_FREE,), ""),
    ("xe container", ["xe ô tô đầu kéo", "sơ mi rơ moóc"], (ACCENT_FREE,), ""),
    ("tài xế", ["người điều khiển xe", "người lái xe"], (ACCENT_FREE,), ""),
    ("vượt đèn đỏ", ["không chấp hành hiệu lệnh của đèn tín hiệu giao thông"], (ACCENT_FREE,), ""),
    ("chạy đèn đỏ", ["không chấp hành hiệu lệnh của đèn tín hiệu giao thông"], (ACCENT_FREE,), ""),
    ("vượt đèn vàng", ["không chấp hành hiệu lệnh của đèn tín hiệu giao thông"], (ACCENT_FREE,), ""),
    ("uống rượu bia", ["trong máu hoặc hơi thở có nồng độ cồn"], (ACCENT_FREE,), ""),
    ("uống rượu", ["trong máu hoặc hơi thở có nồng độ cồn"], (ACCENT_FREE,), ""),
    ("uống bia", ["trong máu hoặc hơi thở có nồng độ cồn"], (ACCENT_FREE,), ""),
    ("say rượu", ["trong máu hoặc hơi thở có nồng độ cồn"], (ACCENT_FREE,), ""),
    ("chạy quá tốc độ", ["chạy quá tốc độ quy định"], (ACCENT_FREE,), ""),
    ("vượt tốc độ", ["chạy quá tốc độ quy định"], (ACCENT_FREE,), ""),
    ("nghe điện thoại", ["sử dụng điện thoại"], (ACCENT_FREE,), ""),
    ("dùng điện thoại", ["sử dụng điện thoại"], (ACCENT_FREE,), ""),
    ("nón bảo hiểm", ["mũ bảo hiểm cho người đi mô tô, xe máy"], (ACCENT_FREE,), ""),
    ("mũ bảo hiểm", ["mũ bảo hiểm cho người đi mô tô, xe máy"], (ACCENT_FREE,), ""),
    ("lấn làn", ["đi không đúng phần đường", "làn đường"], (ACCENT_FREE,), ""),
    ("đi sai làn", ["đi không đúng phần đường", "làn đường"], (ACCENT_FREE,), ""),
    ("đậu xe", ["đỗ xe"], (ACCENT_FREE,), ""),
    ("chở quá người", ["chở quá số người"], (ACCENT_FREE,), ""),
    ("kẹp ba", ["chở theo 02 người"], (ACCENT_FREE,), ""),
    ("kẹp 3", ["chở theo 02 người"], (ACCENT_FREE,), ""),
    ("bấm còi", ["sử dụng còi"], (ACCENT_FREE,), ""),
    ("đăng kiểm", ["kiểm định an toàn kỹ thuật và bảo vệ môi trường"], (ACCENT_FREE,), ""),
    ("camera hành trình", ["thiết bị ghi nhận hình ảnh người lái xe"], (ACCENT_FREE,), ""),
    ("hộp đen", ["thiết bị giám sát hành trình"], (ACCENT_FREE,), ""),
    ("dây an toàn", ["dây đai an toàn"], (ACCENT_FREE,), ""),
    ("đua xe", ["đua xe trái phép"], (), ""),
    ("cà vẹt", ["chứng nhận đăng ký xe"], (ACCENT_FREE,), "cách gọi giấy đăng ký xe ở miền Nam"),
    ("giấy tờ xe", ["chứng nhận đăng ký xe"], (ACCENT_FREE,), ""),
    ("bảo hiểm bắt buộc", ["bảo hiểm bắt buộc trách nhiệm dân sự của chủ xe cơ giới"], (ACCENT_FREE,), ""),
    ("tước bằng", ["tước quyền sử dụng giấy phép lái xe"], (ACCENT_FREE,), ""),
    ("giam bằng", ["tạm giữ", "giấy phép lái xe"], (ACCENT_FREE,), ""),
    ("giam xe", ["tạm giữ phương tiện"], (ACCENT_FREE,), ""),
    ("thu hồi bằng", ["thu hồi giấy phép lái xe"], (ACCENT_FREE,), ""),
    ("trừ điểm bằng lái", ["trừ điểm giấy phép lái xe"], (ACCENT_FREE,), ""),
    ("không có bằng", ["không có giấy phép lái xe"], (ACCENT_FREE,), ""),
    ("bằng hết hạn", ["giấy phép lái xe", "hết hạn sử dụng"], (ACCENT_FREE,), ""),
    ("đổi bằng", ["đổi giấy phép lái xe"], (ACCENT_FREE,), ""),
    ("mất bằng", ["cấp lại giấy phép lái xe"], (ACCENT_FREE,), ""),
    ("làm lại bằng", ["cấp lại giấy phép lái xe"], (ACCENT_FREE,), ""),
    ("thi bằng lái", ["sát hạch lái xe"], (ACCENT_FREE,), ""),
    ("thi bằng", ["sát hạch lái xe"], (ACCENT_FREE,), ""),
    ("thi lái xe", ["sát hạch lái xe"], (ACCENT_FREE,), ""),
    ("thi lý thuyết", ["sát hạch lý thuyết"], (ACCENT_FREE,), ""),
    ("thi thực hành", ["sát hạch thực hành"], (ACCENT_FREE,), ""),
    ("thi sa hình", ["sát hạch lái xe trong hình"], (ACCENT_FREE,), ""),
    ("thi đường trường", ["sát hạch lái xe trên đường"], (ACCENT_FREE,), ""),
    ("thi lại", ["sát hạch lại"], (ACCENT_FREE,), ""),
    ("thi trượt", ["sát hạch", "không đạt"], (ACCENT_FREE,), ""),
    ("thi rớt", ["sát hạch", "không đạt"], (ACCENT_FREE,), "cách nói ở miền Nam"),
    ("người thi", ["thí sinh"], (ACCENT_FREE,), ""),
    ("học lái xe", ["đào tạo lái xe"], (ACCENT_FREE,), ""),
    ("sân thi", ["sân sát hạch"], (ACCENT_FREE,), ""),
    ("trung tâm thi", ["trung tâm sát hạch"], (ACCENT_FREE,), ""),
]

NODES_CODE = r"""
import json, os
from apps.legal.models import LegalDocument, LegalNode
rows = []
for d in LegalDocument.objects.filter(dataset_id=os.environ["LEGAL_TEST_KB"], published_version__isnull=False):
    rows += [[n.key, n.text] for n in LegalNode.objects.filter(version=d.published_version).exclude(text="").order_by("position")]
print("LEGAL_NODES " + json.dumps(rows, ensure_ascii=False))
"""


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip().casefold()


def nodes(dataset_id: str) -> list[tuple[str, str]]:
    env = {**os.environ, "LEGAL_TEST_KB": dataset_id}
    done = subprocess.run(
        [str(HERE / "pilot-stack" / "pilot-stack.sh"), "manage", "shell", "-c", NODES_CODE], env=env, capture_output=True, text=True
    )
    lines = [line for line in done.stdout.splitlines() if line.startswith("LEGAL_NODES ")]
    if done.returncode != 0 or not lines:
        sys.exit(done.stderr[-2000:] or "no nodes")
    return [(key, norm(text)) for key, text in json.loads(lines[-1].removeprefix("LEGAL_NODES "))]


def where(term: str, texts: list[tuple[str, str]]) -> list[str]:
    pattern = re.compile(r"(?<!\w)" + re.escape(norm(term)) + r"(?!\w)")
    return [key for key, text in texts if pattern.search(text)]


def main() -> int:
    dataset_id = json.loads(STATE.read_text(encoding="utf-8"))["dataset_id"]
    texts = nodes(dataset_id)
    rows, missing = [], []
    for phrase, terms, options, why in DRAFT:
        found = []
        for term in terms:
            keys = where(term, texts)
            if not keys:
                missing.append(f"{phrase}: «{term}»")
            found.append(f"«{term}» ở {keys[0]}" + (f" và {len(keys) - 1} nút khác" if len(keys) > 1 else "") if keys else "")
        note = "AI: " + "; ".join(found) + (f". {why}" if why else "")
        rows.append(
            [phrase, "; ".join(terms), "Có" if ACCENT_FREE in options else "Không", "Không" if OFF in options else "Có", "", "", note]
        )
    if missing:
        print("terms not found in the test knowledge base:\n  " + "\n  ".join(missing), file=sys.stderr)
        return 1
    with open(OUT, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(COLUMNS)
        writer.writerows(rows)
    print(f"{OUT.relative_to(HERE)}: {len(rows)} rows ({sum(r[3] == 'Không' for r in rows)} switched off)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
