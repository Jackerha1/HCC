"""Print the procedure tables as one markdown review list for the reviewing officer: for each procedure its scope,
form questions, notes for the reviewer, and every answer line with the cases it applies to and its legal basis.

usage: python export-review-list.py > review.md      (PyYAML needed)
"""

import importlib.util
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("builder", HERE / "build-procedure-chatflow.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def cell(text):
    return " ".join(str(text).split()).replace("|", "\\|")


def cases(when, questions):
    if not when:
        return "mọi trường hợp"
    out = []
    for q in questions:
        if q["ma"] in when:
            labels = [o["nhan"] for o in q["lua_chon"] if o["ma"] in when[q["ma"]]]
            out.append(f"{q['hoi'].rstrip('?')}: " + " / ".join(labels))
    return "; ".join(out)


def main():
    procs = builder.procedures()
    print("# Bảng giấy tờ nháp cần cán bộ duyệt\n")
    print(f"{len(procs)} thủ tục. Mỗi dòng ghi trường hợp áp dụng (theo lựa chọn trong form) và căn cứ pháp lý.\n")
    for n, proc in enumerate(procs, 1):
        questions = proc["form"]["cau_hoi"]
        review = proc["duyet"]
        print(f"## {n}. {proc['ten']}\n")
        print(f"- File: `HCC/HCC/procedures/` mã `{proc['ma']}`; trạng thái: {review['trang_thai']}; "
              f"người soạn: {review['nguoi_soan']}; người duyệt: {review['nguoi_duyet'] or 'chưa có'}.")
        print(f"- Phạm vi: {cell(proc['pham_vi'])}")
        print(f"- Văn bản: {'; '.join(proc['nguon'])}.\n")
        print("Câu hỏi trong form:\n")
        for q in questions:
            print(f"- {q['hoi']} " + " / ".join(o["nhan"] for o in q["lua_chon"]))
        combos = 1
        for q in questions:
            combos *= len(q["lua_chon"])
        print(f"\n({combos} tổ hợp lựa chọn.)\n")
        if review.get("ghi_chu_cho_nguoi_duyet"):
            print("Ghi chú cho người duyệt:\n")
            for note in review["ghi_chu_cho_nguoi_duyet"]:
                print(f"- {cell(note)}")
            print()
        print("| # | Mục | Áp dụng khi | Nội dung | Căn cứ |\n|---|---|---|---|---|")
        i = 0
        for section in proc["tra_loi"]:
            for row in section["dong"]:
                i += 1
                print(f"| {i} | {cell(section['tieu_de'])} | {cell(cases(row.get('khi'), questions))} | "
                      f"{cell(row['noi_dung'])} | {cell(row.get('can_cu') or '')} |")
        print()


main()
