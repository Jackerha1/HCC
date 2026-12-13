"""The answer of a procedure for the options picked in its form, read from the procedure's table (DATA) and the
unit's details (UNIT): the builder puts both before this code, then a main() that names the form's fields.
The table decides every line; no model writes any of it, so the same options always give the same answer."""


def picked_options(data, answers):
    """Option code of each question, from the label (or code) the form returned; None when nothing was picked."""
    out = {}
    for q in data["form"]["cau_hoi"]:
        given = str(answers.get(q["ma"]) or "").strip()
        out[q["ma"]] = next((o["ma"] for o in q["lua_chon"] if given in (o["nhan"], o["ma"])), None)
    return out


def applies(rule, picked):
    """A line shows when each question named in its rule has one of the listed options."""
    return all(picked.get(name) in options for name, options in (rule or {}).items())


def button(label, link=None, message=None, variant="primary"):
    target = f'data-link="{link}"' if link else f'data-message="{message}"'
    return f'<button data-variant="{variant}" {target}>{label}</button>'


def render(data, unit, answers):
    picked = picked_options(data, answers)
    questions = data["form"]["cau_hoi"]
    missing = [q["hoi"] for q in questions if picked[q["ma"]] is None]
    if missing:
        return ("Anh/chị chưa chọn đủ các câu: " + " ".join(missing) + " Anh/chị bấm nút dưới đây để chọn lại.\n\n"
                + button("Chọn lại", message=data["cau_menu"]))
    lines = [f"**{data['ten']}**: hồ sơ theo trường hợp anh/chị đã chọn", ""]
    for q in questions:
        label = next(o["nhan"] for o in q["lua_chon"] if o["ma"] == picked[q["ma"]])
        lines.append(f"- {q['hoi']} **{label}**")
    for section in data["tra_loi"]:
        rows = [row for row in section["dong"] if applies(row.get("khi"), picked)]
        if not rows:
            continue
        lines += ["", f"### {section['tieu_de']}", ""]
        for row in rows:
            indent = "  " * (int(row.get("cap", 1)) - 1)
            cite = f" *(Căn cứ: {row['can_cu'].strip()})*" if row.get("can_cu") else ""
            lines.append(f"{indent}- {row['noi_dung'].strip()}{cite}")
    lines += ["", "---", ""]
    lines += [f"- {note}" for note in data["luu_y"]]
    lines += ["", f"**Liên hệ:** {unit['ten']}. Địa chỉ: {unit['dia_chi']}. Điện thoại: {unit['dien_thoai']}. "
              f"Giờ làm việc: {unit['gio_lam_viec']}.", ""]
    for link in data["lien_ket"]:
        if applies(link.get("khi"), picked):
            lines += [button(link["nhan"], link=link["url"]), ""]
    return "\n".join(lines).strip()
