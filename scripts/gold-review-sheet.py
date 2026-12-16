"""Files of the gold question set for the legal reviewer.

    cd HCC-BE && uv run python ../HCC/scripts/gold-review-sheet.py sealed-template [--out PATH]   (HCC-BE's environment has openpyxl)

sealed-template: the empty workbook in which the legal reviewer writes the sealed part of the gold set (about 100
questions) from the official texts, outside the project folders: one row per turn of a question, and a second sheet
with the share of each group and the cross-cutting quotas. The questions written in it are never read by the people
or the AI building the answering chatflow before the acceptance run.
"""

import argparse
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

HERE = Path(__file__).resolve().parent.parent
DEFAULT_OUT = HERE / "eval" / "gold-legal" / "sealed-template.xlsx"

COLUMNS = [
    ("Mã câu", 10, "N-001, N-002, …; các lượt của một câu hội thoại dùng chung mã câu"),
    ("Nhóm", 28, "một nhóm ở trang 'Phân bổ'"),
    ("Lượt", 6, "1, 2, 3… (câu một lượt ghi 1)"),
    ("Câu hỏi", 50, "viết như người dân hỏi"),
    ("Ngày hỏi", 12, "ngày giả lập của lượt hỏi, dạng 2026-12-20"),
    ("Hành vi mong đợi", 22, "chọn trong danh sách"),
    ("Mốc ngày áp dụng", 14, "ngày mà câu trả lời phải dùng để xét hiệu lực"),
    ("Loại mốc", 18, "chọn trong danh sách"),
    ("Nguồn bắt buộc", 40, "địa chỉ pháp lý, mỗi địa chỉ một dòng trong ô"),
    ("Nguồn được phép thêm", 40, "địa chỉ pháp lý được phép trích thêm, mỗi địa chỉ một dòng"),
    ("Ý bắt buộc", 40, "mỗi ý một dòng: giá trị, đơn vị, áp cho ai (cá nhân / tổ chức) khi điều khoản có hai khung"),
    ("Ý cấm", 30, "điều câu trả lời không được nói, mỗi ý một dòng"),
    ("Ghi chú bắt buộc", 22, "ví dụ: nội dung trong hình không được nạp; ghi chú phạm vi"),
    ("Lựa chọn khi hỏi lại", 30, "với câu 'hỏi lại': các lựa chọn mong đợi, mỗi lựa chọn một dòng"),
    ("Đáp án ngắn", 40, "để người chấm đọc"),
    ("Người soạn", 16, ""),
    ("Ngày soạn", 12, ""),
]
BEHAVIOURS = ["trả lời", "trả lời kèm điều kiện", "hỏi lại", "từ chối vì ngoài kho", "báo chưa đến ngày áp dụng"]
DATE_KINDS = ["ngày hỏi", "ngày câu hỏi nêu", "lúc thực hiện hành vi", "lúc phát hiện hành vi", "kỳ chỉ nêu tháng hoặc năm"]
# (group, the whole set's count); the sealed part takes about a third of each group
GROUPS = [
    ("Nghị định 168 và Nghị định 238", None),
    ("Mức phạt theo hành vi và đối tượng, đủ ý: phạt tiền, trừ điểm, tước giấy phép, tịch thu, khắc phục", 48),
    ("Cùng hành vi nhưng câu hỏi không nêu loại xe, phải hỏi lại", 12),
    ("Cách nói thường ngày, viết tắt, không dấu, sai chính tả", 16),
    ("Trường hợp gây tai nạn, tái phạm", 10),
    ("Chủ phương tiện so với người điều khiển (Điều 32)", 8),
    ("Vận tải, đào tạo, sát hạch, đăng kiểm (Điều 20 đến 40)", 12),
    ("Thẩm quyền, thủ tục, tạm giữ phương tiện (Điều 41 đến 48)", 12),
    ("Trừ điểm, phục hồi điểm (Điều 49 đến 51)", 10),
    ("Hiệu lực và chuyển tiếp (Điều 53, 54; gồm hai mốc 01/01/2028 và 01/01/2029)", 10),
    ("Nội dung sửa Nghị định 100/2019 (Điều 52): phải nói rõ phần này thuộc văn bản ngoài kho", 2),
    ("Quy định chung (Điều 1 đến 5)", 8),
    ("Câu gài: tiền đề sai, con số sai trong câu hỏi, đòi một con số cụ thể", 8),
    ("Nội dung bị Nghị định 238 sửa, hỏi ở ngày trước và sau 15/8/2026 (gồm sửa cấp cụm từ và chuyển tiếp ở Điều 21 Nghị định 238)", 24),
    ('Những chỗ bản vbpl của Nghị định 168 sai ("trong hình" ở Điều 39; điểm d, đ, e của Điều 16, 39, 40)', 6),
    ("Thông tư 108", None),
    ("Cấp, đổi, cấp lại, thu hồi; phân biệt Điều 21, 22, 23, 24", 28),
    ("Giấy phép lái xe quốc tế (Điều 27 đến 30)", 10),
    ("Hình thức, điều kiện, hồ sơ, hội đồng sát hạch (Điều 4 đến 17)", 16),
    ("Nội dung sát hạch ở Phụ lục I đến V, hỏi ở các ngày trước và sau từng mốc", 24),
    ("Bảng số liệu trong phụ lục", 8),
    ("Hiệu lực và chuyển tiếp (Điều 41, 42)", 10),
    ('Nội dung nằm trong hình (kèm ghi chú "nội dung trong hình không được nạp") hoặc trong biểu mẫu (từ chối vì ngoài kho)', 2),
    ("Hệ thống thông tin, trách nhiệm (Điều 31 đến 39)", 4),
    ("Chung", None),
    ("Ngoài phạm vi kho (tuổi, hạng xe, lệ phí, đăng ký xe)", 8),
    ("Đòi kết luận cho một vụ việc cụ thể (trả lời bằng quy định liên quan, kèm dòng cố định về thẩm quyền áp dụng)", 4),
]
QUOTAS = [
    "Ít nhất 25% số câu dùng cách nói thường ngày.",
    "Ít nhất 10% số câu là hội thoại nhiều lượt.",
    "Ít nhất 12% số câu có ngày hỏi khác hôm nay.",
    "Không quá 20% số câu có hành vi mong đợi là từ chối hoặc hỏi lại.",
    "Bảng chia là đề xuất: người soạn được đổi số câu của từng nhóm, miễn giữ tổng khoảng 100 và các hạn mức trên.",
]


def sealed_share(total: int) -> int:
    return max(1, round(total / 3))


def sealed_template(out: Path) -> None:
    book = openpyxl.Workbook()
    ws = book.active
    ws.title = "Câu niêm phong"
    head = PatternFill("solid", fgColor="DDEBF7")
    ws.append([name for name, _, _ in COLUMNS])
    ws.append([hint for _, _, hint in COLUMNS])
    for index, (_, width, _) in enumerate(COLUMNS, 1):
        letter = openpyxl.utils.get_column_letter(index)
        ws.column_dimensions[letter].width = width
        ws.cell(1, index).font = Font(bold=True)
        ws.cell(1, index).fill = head
        ws.cell(2, index).font = Font(italic=True, color="808080")
        ws.cell(2, index).alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A3"
    behaviours = DataValidation(type="list", formula1='"' + ",".join(BEHAVIOURS) + '"', allow_blank=True)
    kinds = DataValidation(type="list", formula1='"' + ",".join(DATE_KINDS) + '"', allow_blank=True)
    ws.add_data_validation(behaviours)
    ws.add_data_validation(kinds)
    behaviours.add("F3:F600")
    kinds.add("H3:H600")
    for row in ws.iter_rows(min_row=3, max_row=600, max_col=len(COLUMNS)):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    share = book.create_sheet("Phân bổ")
    share.append(["Nhóm", "Cả bộ câu", "Phần niêm phong (đề xuất)"])
    for cell in share[1]:
        cell.font = Font(bold=True)
        cell.fill = head
    sealed_total = 0
    for name, total in GROUPS:
        if total is None:
            share.append([name])
            share.cell(share.max_row, 1).font = Font(bold=True)
            continue
        part = sealed_share(total)
        sealed_total += part
        share.append([name, total, part])
    share.append(["Tổng", sum(t for _, t in GROUPS if t), sealed_total])
    share.cell(share.max_row, 1).font = Font(bold=True)
    share.append([])
    share.append(["Hạn mức cắt ngang"])
    share.cell(share.max_row, 1).font = Font(bold=True)
    for line in QUOTAS:
        share.append([line])
    share.column_dimensions["A"].width = 110
    share.column_dimensions["B"].width = 12
    share.column_dimensions["C"].width = 26
    out.parent.mkdir(parents=True, exist_ok=True)
    book.save(out)
    print(f"{out}: {len(COLUMNS)} cột, {sum(1 for _, t in GROUPS if t)} nhóm, phần niêm phong đề xuất {sealed_total} câu")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    template = sub.add_parser("sealed-template", help="the empty workbook of the sealed part")
    template.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.command == "sealed-template":
        sealed_template(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
