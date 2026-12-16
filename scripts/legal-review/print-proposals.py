"""Print the machine proposals about a set of legal acts as files for the legal reviewer.

Local and read-only: builds the clause tree of every bundle (manifest.json), runs apps.legal.analysis on them
together, and writes one CSV per kind of proposal (UTF-8 with BOM, so Excel opens the Vietnamese text as is) plus a
summary (README.md) with the counts. Every row carries the node key and the sentence it was read from, and empty
review columns (Đúng/Sai/Sửa, ghi chú, người duyệt, ngày duyệt). Nothing is applied or approved here.

Run from HCC-BE:
  PYTHONPATH=. HCC_ENV_FILE=local-dev.vars DJANGO_SETTINGS_MODULE=config.test_settings \
    uv run python ../HCC/scripts/legal-review/print-proposals.py --manifest <manifest.json> [--manifest ...] \
    --seeds <folder with behaviour-groups-seed.csv and scope-notes-seed.csv> --out <folder>
"""

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

import django

django.setup()

from apps.legal import analysis, bundle, tree  # noqa: E402
from apps.legal.tree import Tree  # noqa: E402

REVIEW = ["Đúng/Sai/Sửa", "Ghi chú của người duyệt", "Người duyệt", "Ngày duyệt"]
OP_NAMES = {
    "replace": "thay thế",
    "insert": "bổ sung",
    "replace_article": "thay cả điều",
    "replace_paragraph": "thay một đoạn",
    "removed": "không còn trong điều mới",
    "insert_after": "bổ sung vào sau cụm từ mốc",
    "insert_before": "bổ sung vào trước cụm từ mốc",
    "delete": "bỏ cụm từ",
    "repeal": "bãi bỏ điểm",
}
REASONS = {
    "not_found": "không thấy cụm từ trong nút đích",
    "ambiguous": "cụm từ xuất hiện từ hai lần trở lên",
    "case_mismatch": "chỉ khớp khi bỏ qua hoa thường",
    "other_failed": "phép sửa khác trên cùng nút không áp được",
    "target_missing": "không có nút đích",
}
STATUS = {
    "proposed": "đề xuất",
    "needs_scope": "cần người chỉ phạm vi",
    "depends_on_other_law": "phụ thuộc văn bản khác",
    "to_human": "chuyển cho người",
}


def label(kb: dict[str, Tree], key: str) -> str:
    doc, _, path = key.partition("#")
    node = kb[doc].by_path.get(path) if doc in kb else None
    return node.label if node is not None else key


def text(kb: dict[str, Tree], key: str) -> str:
    doc, _, path = key.partition("#")
    node = kb[doc].by_path.get(path) if doc in kb else None
    return node.text if node is not None else ""


def write(out: Path, name: str, header: list[str], rows: list[list[object]]) -> int:
    with open(out / name, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header + REVIEW)
        for row in rows:
            w.writerow([("" if v is None else v) for v in row] + [""] * len(REVIEW))
    return len(rows)


def keys_cell(kb: dict[str, Tree], keys: list[str]) -> str:
    return "\n".join(f"{k} ({label(kb, k)})" for k in keys)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--manifest", action="append", required=True, type=Path)
    parser.add_argument("--seeds", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    trees = [tree.build(bundle.load(m)) for m in args.manifest]
    kb = {t.doc_number: t for t in trees}
    a = analysis.analyse(kb, seeds=args.seeds)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}

    # profile, replacements, transitional, outside the knowledge base
    rows = []
    outside = []
    for doc in kb:
        for p in a.profiles[doc]:
            if p.kind == "outside_kb":
                v = p.value
                outside.append([doc, v["doc"], v["name"], v["count"], "\n".join(v["nodes"]), p.evidence_text])
                continue
            value = "; ".join(f"{k}={v}" for k, v in p.value.items() if v not in ("", [], None))
            rows.append([doc, p.kind, value, p.evidence_key, label(kb, p.evidence_key), p.evidence_text])
    counts["ho-so-van-ban.csv"] = write(
        out, "ho-so-van-ban.csv", ["Văn bản", "Loại", "Giá trị đề xuất", "Mã nút", "Nhãn nguồn", "Câu gốc"], rows
    )
    counts["van-ban-ngoai-kho.csv"] = write(
        out,
        "van-ban-ngoai-kho.csv",
        [
            "Văn bản nhắc",
            "Số hiệu văn bản ngoài kho",
            "Tên (khi không có số hiệu)",
            "Số lần nhắc",
            "Các nút nhắc",
            "Câu gốc (lần nhắc đầu)",
        ],
        outside,
    )

    # effect rules
    rows = []
    for doc in kb:
        for p in a.rules[doc]:
            v = p.value
            candidates = "\n".join(f"{c['key']} ({label(kb, c['key'])}): «{c['match']}»" for c in v["candidates"])
            partial = "toàn bộ hay một phần: cần xác nhận" if v["partial"] else ""
            rows.append(
                [
                    doc,
                    v["doc"],
                    STATUS[p.status],
                    "có" if v["default"] else "",
                    "bãi bỏ" if v["repeal"] else "",
                    v["start"],
                    v["end"],
                    keys_cell(kb, v["scope"]),
                    partial,
                    v["topic"],
                    candidates,
                    keys_cell(kb, v["spread"]),
                    v["depends"],
                    keys_cell(kb, v.get("except", [])),
                    v["note"],
                    p.evidence_key,
                    p.evidence_text,
                ]
            )
    counts["quy-tac-hieu-luc.csv"] = write(
        out,
        "quy-tac-hieu-luc.csv",
        [
            "Văn bản chứa câu gốc",
            "Văn bản được áp quy tắc",
            "Trạng thái",
            "Dòng mặc định",
            "Bãi bỏ",
            "Từ ngày",
            "Hết hiệu lực từ ngày",
            "Phạm vi (nút)",
            "Toàn bộ hay một phần",
            "Chủ đề (khi câu không nêu nút)",
            "Nút ứng viên và cụm chữ khớp",
            "Có thể bị kéo theo (cần xác nhận)",
            "Phụ thuộc văn bản khác",
            "Trừ",
            "Ghi chú của máy",
            "Mã nút câu gốc",
            "Câu gốc",
        ],
        rows,
    )

    # post-amendment addresses
    rows = []
    for r in a.table.rows:
        rows.append(
            [
                r.doc,
                r.address,
                OP_NAMES.get(r.op, r.op),
                r.node_key,
                label(kb, r.node_key) if r.node_key else "",
                r.replaced,
                r.since,
                "có" if r.usable else "không (văn bản ngoài kho)",
                r.statement_key,
                text(kb, r.statement_key),
            ]
        )
    counts["dia-chi-sau-sua-doi.csv"] = write(
        out,
        "dia-chi-sau-sua-doi.csv",
        [
            "Văn bản được sửa",
            "Địa chỉ",
            "Phép sửa",
            "Nút giữ địa chỉ",
            "Nhãn nút",
            "Nút bị thay",
            "Từ ngày",
            "Dùng để trả lời",
            "Câu lệnh",
            "Chữ câu lệnh",
        ],
        rows,
    )

    # phrase-level edits with the merged sentences
    rows = []
    for doc in kb:
        am = a.amendments[doc]
        merged = {}
        for m in am.merged:
            for src in m.sources[1:]:
                merged.setdefault((src, m.node_key), m.text)
        for op in am.phrase_ops:
            sentence = ""
            if op.status == "merged_proposed":
                sentence = merged.get((op.item_key, op.match_key), "")
            rows.append(
                [
                    op.item,
                    op.index + 1,
                    OP_NAMES.get(op.op, op.op),
                    op.target,
                    label(kb, op.target),
                    op.old,
                    op.new,
                    {"merged_proposed": "máy ghép được", "repeal_proposed": "đề xuất hết hiệu lực", "to_human": "chuyển cho người"}.get(
                        op.status, op.status
                    ),
                    REASONS.get(op.reason, op.reason),
                    op.found,
                    op.match_key,
                    text(kb, op.match_key) if op.match_key else text(kb, op.target),
                    sentence,
                    op.item_key,
                    text(kb, op.item_key),
                ]
            )
    counts["sua-doi-cum-tu.csv"] = write(
        out,
        "sua-doi-cum-tu.csv",
        [
            "Mục",
            "Phép thứ",
            "Phép sửa",
            "Nút đích",
            "Nhãn nút đích",
            "Cụm từ cũ hoặc cụm từ mốc",
            "Cụm từ mới",
            "Kết quả",
            "Lý do chuyển cho người",
            "Chỗ khớp khi bỏ qua hoa thường",
            "Nút chứa chỗ khớp",
            "Nguyên văn nút chứa chỗ khớp",
            "Câu đã ghép đề xuất",
            "Mã nút mục sửa đổi",
            "Nguyên văn mục sửa đổi",
        ],
        rows,
    )

    # subject labels and near-duplicates
    rows = [[doc, p.evidence_key, p.value["label"], p.evidence_text] for doc in kb for p in a.labels[doc]]
    counts["nhan-doi-tuong.csv"] = write(
        out, "nhan-doi-tuong.csv", ["Văn bản", "Điều", "Nhãn đối tượng đề xuất", "Tiêu đề Điều (câu gốc)"], rows
    )
    rows = []
    for doc in kb:
        for i, p in enumerate(a.duplicates[doc], start=1):
            rows.append([doc, i, len(p.value["keys"]), keys_cell(kb, p.value["keys"]), p.evidence_text])
    counts["nhom-gan-trung.csv"] = write(out, "nhom-gan-trung.csv", ["Văn bản", "Nhóm", "Số nút", "Các nút", "Nguyên văn (nút đầu)"], rows)

    # behaviour groups
    rows = []
    for doc in kb:
        for p in a.groups.get(doc, []):
            v = p.value
            base = "\n".join(f"{name or '(chưa có nhãn)'}: {', '.join(k.split('#')[1] for k in keys)}" for name, keys in v["base"].items())
            rows.append(
                [
                    doc,
                    v["name"],
                    " | ".join(v["keywords"]),
                    STATUS[p.status],
                    base,
                    ", ".join(k.split("#")[1] for k in v["accident"]),
                    ", ".join(k.split("#")[1] for k in v["points"]),
                    ", ".join(k.split("#")[1] for k in v["suspension"]),
                ]
            )
    counts["nhom-hanh-vi.csv"] = write(
        out,
        "nhom-hanh-vi.csv",
        ["Văn bản", "Hành vi", "Từ khóa", "Trạng thái", "Mức cơ bản theo đối tượng", "Gây tai nạn", "Trừ điểm", "Tước giấy phép"],
        rows,
    )

    # scope notes
    rows = [[p.value["line"], keys_cell(kb, p.value["targets"]), p.value["note"], p.value["basis"], p.evidence_text] for p in a.notes]
    rows += [[u["line"], f"CHƯA GIẢI ĐƯỢC: {u['scope']}", u["note"], "", ""] for u in a.notes_unresolved]
    counts["ghi-chu-pham-vi.csv"] = write(
        out, "ghi-chu-pham-vi.csv", ["Dòng trong file gốc", "Phạm vi", "Lời nhắc", "Căn cứ", "Câu căn cứ"], rows
    )

    # references
    rows = []
    for doc in kb:
        for u in a.refs[doc].unresolved:
            rows.append([doc, u.node_key, label(kb, u.node_key), u.ref.text, u.reason, u.sentence])
        for u in a.companions[doc].unresolved:
            rows.append([doc, u.node_key, label(kb, u.node_key), u.ref.text, u.reason, u.sentence])
    counts["dan-chieu-chua-giai.csv"] = write(
        out, "dan-chieu-chua-giai.csv", ["Văn bản", "Mã nút", "Nhãn nút", "Dẫn chiếu", "Lý do", "Câu"], rows
    )

    # summary
    lines = ["# Đề xuất của máy về ba văn bản thử (sinh tự động)", ""]
    lines.append(
        "Sinh bằng `HCC/scripts/legal-review/print-proposals.py` (gọi `apps.legal.analysis.analyse`). Không đề xuất nào đã được áp dụng."
    )
    lines.append("")
    lines.append("## Số liệu")
    lines.append("")
    columns = [
        "Văn bản",
        "Dẫn chiếu giải được",
        "Ra văn bản khác",
        "Chưa giải được",
        "Quan hệ sửa đổi (nút khối)",
        "Phép sửa cụm từ",
        "Câu đã ghép",
        "Dữ kiện số",
        "Liên kết phạt bổ sung/trừ điểm",
    ]
    lines.append("| " + " | ".join(columns) + " |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for doc in kb:
        r, am = a.refs[doc], a.amendments[doc]
        cells = [doc, len(r.resolved), len(r.external), len(r.unresolved), len(am.relations)]
        cells += [len(am.phrase_ops), len(am.merged), len(a.facts[doc]), len(a.companions[doc].links)]
        lines.append("| " + " | ".join(str(c) for c in cells) + " |")
    lines.append("")
    ops = [op for doc in kb for op in a.amendments[doc].phrase_ops]
    if ops:
        status = Counter(op.status for op in ops)
        targets = {op.target for op in ops if op.op != "repeal"}
        merged_targets = {op.target for op in ops if op.status == "merged_proposed"}
        human_targets = targets - merged_targets
        lines.append(
            f"Sửa đổi cấp cụm từ: {len(ops)} phép sửa trên {len({op.target for op in ops})} nút đích; "
            f"{len(targets)} nút bị sửa cụm từ, máy ghép được {len(merged_targets)}, chuyển cho người {len(human_targets)}; "
            f"{status['repeal_proposed']} điểm bị bãi bỏ (đề xuất ngày hết hiệu lực)."
        )
        for op in ops:
            if op.status == "to_human":
                lines.append(
                    f"- Mục {op.item}, {op.target}: {REASONS.get(op.reason, op.reason)}"
                    + (f" (chỗ khớp: «{op.found}» ở {op.match_key})" if op.found else "")
                )
        lines.append("")
    statuses = Counter(p.status for p in a.proposals())
    lines.append(f"Tổng số đề xuất: {sum(statuses.values())} ({', '.join(f'{STATUS[k]}: {v}' for k, v in statuses.items())}).")
    lines.append("")
    lines.append("## Các file")
    lines.append("")
    for name, n in counts.items():
        lines.append(f"- `{name}`: {n} dòng")
    (out / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(counts)} CSV files and README.md to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
