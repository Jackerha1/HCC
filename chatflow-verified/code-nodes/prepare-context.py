import json

MAX_BLOCKS = 9


def doc_label(name):
    base = (name or "").split(" - ")[0].strip()
    if "107/2026/TT-BCA" in base:
        return "Thông tư 107/2026/TT-BCA (QCVN 15:2026/BCA)"
    return base


def amendment_note(a):
    """The line telling the quote step that part of an article was amended or repealed."""
    by, since = full_name(a[3]), AMENDING[a[3]][1]
    if a[7].startswith("Bãi bỏ"):
        part = ", ".join(f"khoản {k}" if v is None else f"điểm {', '.join(v)} khoản {k}" for k, v in a[2].items())
        return (f"LƯU Ý: {part} Điều {a[1]} {full_name(a[0])} đã bị bãi bỏ bởi {amendment_ref(a)}, "
                f"hiệu lực từ {since}. Không trích phần đã bị bãi bỏ.")
    return (f"LƯU Ý: Điều {a[1]} {full_name(a[0])} đã được {amendment_ref(a)} ({a[7]}) sửa đổi, "
            f"hiệu lực từ {since}. Phần bị sửa phải lấy theo {by}.")


def again_note(own, later):
    """The line telling the quote step that an amending line was itself replaced by a later document."""
    return (f"LƯU Ý: {amendment_ref(own)} ({own[7]} {full_name(own[0])}) đã được {amendment_ref(later)} "
            f"sửa đổi lại, hiệu lực từ {AMENDING[later[3]][1]}. Phần này phải lấy theo {full_name(later[3])}.")


def main(main_result: list, amend_result: list, need_amend: float) -> dict:
    """Number the retrieved chunks as ĐOẠN 1..n for the quote step; mark the articles that later documents
    amend and the amending lines amended again. The chunk text itself is passed on unchanged."""
    items = list(main_result or [])
    if need_amend:
        items += list(amend_result or [])
    blocks, seen = [], set()
    for item in items:
        meta = item.get("metadata") or {}
        key = meta.get("segment_id") or item.get("content")
        if key in seen:
            continue
        seen.add(key)
        name = meta.get("document_name") or item.get("title") or ""
        lines = (item.get("content") or "").split("\n")
        header = ""
        if lines and lines[0].startswith("[") and lines[0].rstrip().endswith("]"):
            header = lines[0].strip()[1:-1]  # number, issuer, effective date of the document
            lines = lines[1:]
        text = "\n".join(lines).strip()
        current, again = chunk_amendments(so_hieu(name), text)
        notes = [amendment_note(a) for a in current] + [again_note(own, later) for own, later in again]
        blocks.append({"n": len(blocks) + 1, "doc": doc_label(name), "so_hieu": so_hieu(name),
                       "notes": sorted(set(notes)), "text": text, "header": header})
        if len(blocks) >= MAX_BLOCKS:
            break
    parts = []
    for b in blocks:
        head = f"=== ĐOẠN {b['n']} | {b['doc']} ==="
        parts.append("\n".join([head, *b["notes"], b["text"]]))
    return {"context": "\n\n".join(parts), "blocks": json.dumps(blocks, ensure_ascii=False),
            "block_count": len(blocks)}
