"""The machine check of the legal gold set, against the clause trees exported from the test knowledge base.

    cd HCC-BE && unset VIRTUAL_ENV && uv run --quiet python ../HCC/scripts/gold-precheck.py GOLD --trees ../HCC/eval/gold-legal
    uv run --quiet python ../HCC/scripts/gold-precheck.py --sealed "<sealed workbook>" --trees ../HCC/eval/gold-legal

GOLD is a draft (`.jsonl`, one question per line) or an approved set (`.json`). Every turn of a question is checked: its
nodes exist and may be cited, every quotation is verbatim in the node it names, the required nodes apply on the expected
date, every required fact (value, unit, whom it applies to) is in a required node, the behaviour fits the question's
group. Then the whole set: the count of each group, the cross-cutting quotas, no question twice, the before/after pairs of
the Nghị định 238 group and of the two deferred milestones, and the overlap of everyday-words questions with their
clause. With no problem, the nodes each turn may cite (`allowed_computed`) are written to the computed file the grader
reads (`gold-open-computed.json` beside the set), stamped with the set's hash and the knowledge base revision.

An approved set carries the source hashes of each act; when the trees now come from other sources, the questions whose
nodes changed (against `tree-at-approval.json`) go back to the reviewer.

--sealed reads the workbook the legal reviewer writes outside the project (legal addresses, not node keys, turned into
nodes at each turn's expected date) and prints only row numbers and problem codes, never a word of the file; the computed
file is written beside the workbook and holds only question ids, node keys and the revision stamp.
"""

import argparse
import json
import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gold_common as common  # noqa: E402

FORMAT = 1
STOP_KINDS = ("quote", "chapter", "section", "preamble")
TOP_KINDS = ("article", "annex", "form")
UNUSABLE = ("form", "none", "foreign_text")
NOT_APPLIED = ("not_yet", "ended")
ANSWERS = ("answer", "answer_conditional")
QUOTAS = (
    ("quota_colloquial", 0.25, "min"),
    ("quota_multi_turn", 0.10, "min"),
    ("quota_other_date", 0.12, "min"),
    ("quota_refuse_ask", 0.20, "max"),
)
OVERLAP_LIMIT = 0.3


def doc_of(key: str) -> str:
    return key.split("#", 1)[0]


def path_of(key: str) -> str:
    return key.split("#", 1)[1] if "#" in key else ""


def covers(outer: str, inner: str) -> bool:
    return inner == outer or inner.startswith(outer + ".")


def status_on(effect: list, day: str) -> str:
    status = effect[0][1] if effect else "in_force"
    for since, value in effect[1:]:
        if since <= day:
            status = value
    return status


def problem(qid: str, turn: int, code: str, detail: str = "") -> dict:
    return {"id": qid, "turn": turn, "code": code, "detail": detail}


# --- the trees -----------------------------------------------------------------------------------------------------------


class Trees:
    """The exported trees of one knowledge base revision, merged."""

    def __init__(self, files: list[dict]):
        if not files:
            raise SystemExit("không có file cây tree-*.json")
        revisions = {(t["dataset_id"], t["kb_revision"]) for t in files}
        if len(revisions) != 1:
            raise SystemExit(f"các file cây thuộc nhiều phiên bản kho: {sorted(revisions)}")
        self.dataset_id, self.kb_revision = next(iter(revisions))
        self.revision_status = files[0].get("revision_status", "")
        self.headers = {t["doc"]: {k: v for k, v in t.items() if not isinstance(v, list)} for t in files}
        self.nodes = {n["key"]: n for t in files for n in t["nodes"]}
        self.children: dict[str, list[str]] = defaultdict(list)
        for node in self.nodes.values():
            if node["parent"]:
                self.children[node["parent"]].append(node["key"])
        self.addresses: dict[tuple[str, str], list[dict]] = defaultdict(list)
        self.replaced_articles: dict[tuple[str, str], dict] = {}
        for t in files:
            for row in t["addresses"]:
                self.addresses[(row["doc"], row["address"])].append(row)
                if row["op"] == "replace_article" and "." not in row["address"] and row["address"].startswith("D"):
                    self.replaced_articles[(row["doc"], row["address"])] = row
        self.relations: dict[str, list[dict]] = defaultdict(list)
        for t in files:
            for row in t["relations"]:
                self.relations[row["kind"]].append(row)
        self.groups = [g for t in files for g in t["groups"]]
        self.rules = [r for t in files for r in t["effect_rules"]]
        self.labels = {common.norm(n["label"]): n["key"] for n in self.nodes.values()}
        self.subjects = {common.norm(n["subject"]) for n in self.nodes.values() if n["subject"]}
        self._near: dict[str, set[str]] = defaultdict(set)
        for group in self.groups:
            if group["kind"] == "near_duplicate":
                for member in group["members"]:
                    self._near[member] |= set(group["members"]) - {member}

    @classmethod
    def load(cls, folder: Path) -> "Trees":
        return cls([json.loads(p.read_text(encoding="utf-8")) for p in common.tree_files(Path(folder))])

    def label(self, key: str) -> str:
        return self.nodes[key]["label"]

    def status(self, key: str, day: str) -> str:
        return status_on(self.nodes[key]["effect"], day)

    def descendants(self, key: str) -> list[str]:
        out, queue = [], list(self.children.get(key, []))
        while queue:
            child = queue.pop(0)
            out.append(child)
            queue.extend(self.children.get(child, []))
        return out

    def near(self, key: str) -> set[str]:
        return self._near.get(key, set())

    def resolve(self, doc: str, path: str, day: str) -> tuple[str | None, str | None]:
        """The node holding an address of an act on a day (the post-amendment address table), or a problem code."""
        rows = [r for r in self.addresses.get((doc, path), []) if r["since"] and r["since"] <= day]
        if rows:
            return max(rows, key=lambda r: r["since"])["node"], None
        whole = self.replaced_articles.get((doc, path.split(".")[0]))
        if whole is not None and whole["since"] and whole["since"] <= day:
            return None, "address_gone"
        key = f"{doc}#{path}"
        if key in self.nodes:
            return key, None
        return None, ("address_not_yet" if self.addresses.get((doc, path)) else "address_unknown")

    def address(self, text: str, day: str) -> tuple[str | None, str | None]:
        """The node a legal address (or a node key) names on a day, or a problem code."""
        text = common.norm(text)
        if "#" in text:
            return (text, None) if text in self.nodes else (None, "address_unknown")
        parsed = common.address(text)
        if parsed is None:
            return None, "address_unreadable"
        doc, path = parsed
        if doc not in self.headers:
            return None, "address_unknown"
        return self.resolve(doc, path, day)

    def holder(self, key: str, day: str) -> str | None:
        """The node read on a day for a node (its address may be held by a newer wording), None when not applied."""
        if key not in self.nodes:
            return None
        if self.nodes[key]["quoted"]:
            return key
        held, _code = self.resolve(doc_of(key), path_of(key), day)
        if held is None or self.status(held, day) in NOT_APPLIED:
            return None
        return held

    def ancestors(self, key: str, day: str) -> list[str]:
        """The article heading and opening lines above a node; for a node of a quoted block, also those of the amended act
        above its post-amendment address, as read on the day."""
        out = []
        parent = self.nodes[key]["parent"]
        while parent in self.nodes:
            node = self.nodes[parent]
            if node["kind"] in STOP_KINDS:
                break
            out.append(parent)
            if node["kind"] in TOP_KINDS:
                break
            parent = node["parent"]
        amended = self.nodes[key]["amended"] or {}
        if self.nodes[key]["quoted"] and amended.get("doc") in self.headers and amended.get("address"):
            parts = amended["address"].split(".")
            for n in range(len(parts) - 1, 0, -1):
                held = self.holder(f"{amended['doc']}#{'.'.join(parts[:n])}", day)
                if held:
                    out.append(held)
        return out

    def statement(self, key: str) -> str:
        """The amending statement a node of a quoted block belongs to (the parent of its quote node)."""
        current = self.nodes.get(key)
        while current is not None and current["kind"] != "quote":
            current = self.nodes.get(current["parent"])
        return current["parent"] if current is not None else ""

    def original_address(self, key: str) -> tuple[str, str] | None:
        """The address in the amended act a node stands for: its own, or the one its quoted block amends."""
        node = self.nodes[key]
        amended = node["amended"] or {}
        if node["quoted"]:
            return (amended["doc"], amended["address"]) if amended.get("doc") in self.headers and amended.get("address") else None
        return doc_of(key), path_of(key)

    def note_kinds(self, key: str) -> set[str]:
        return set(self.nodes[key]["notes"])


# --- the nodes a turn may cite -------------------------------------------------------------------------------------------


def _wording(trees: Trees, key: str, day: str) -> set[str]:
    """The statements that replaced a phrase in a node by the date (the amending act's default rule has started):
    quoted with it wherever it is shown, an opening line included."""
    started = {r["default_of"] for r in trees.rules if r["default_of"] and (r["start"] or "") > day}
    edits = [row for row in trees.relations.get("phrase_edit", []) if (row["value"].get("target") or row["target"]) == key]
    return {row["evidence"] for row in edits if doc_of(row["evidence"]) not in started}


def _related(trees: Trees, key: str, day: str, opening: bool) -> set[str]:
    """The nodes the answering code adds for a node, one step along the usable relations. A node written only as the
    opening line of another written node stands for itself, not for the other items under it."""
    out: set[str] = set()
    subtree = {key} if opening else {key, *trees.descendants(key)}
    node = trees.nodes[key]
    doc = doc_of(key)
    for row in trees.relations.get("companion", []):
        if any(b in subtree or covers(b, key) for b in row["value"].get("behaviours") or []):
            out.add(trees.holder(row["evidence"], day) or "")
    for row in trees.relations.get("reference", []):
        if row["evidence"] in subtree:
            out |= {trees.holder(t, day) or "" for t in row["value"].get("keys") or [] if t != key}
    article = f"{doc}#{path_of(key).split('.')[0]}"
    for group in trees.groups:
        value = group["value"]
        if group["kind"] != "behaviour" or not any(key in keys for keys in (value.get("base") or {}).values()):
            continue
        for kind in ("points", "suspension", "accident"):
            out |= {trees.holder(m, day) or "" for m in value.get(kind) or [] if covers(article, m)}
    docs = {doc}
    amended = node["amended"] or {}
    if node["quoted"] and amended.get("doc"):
        docs.add(amended["doc"])
    for row in trees.addresses.get((doc, path_of(key)), []):
        docs.add(doc_of(row["node"]))
    for row in trees.relations.get("transitional", []):
        if doc_of(row["evidence"]) in docs:
            out |= {row["evidence"], *trees.descendants(row["evidence"])}
    for rule in trees.rules:
        if rule["default_of"] == doc or any(covers(s, key) for s in rule["whole"] + rule["part"]):
            out.add(rule["key"])
    if node["quoted"] and amended.get("doc") in trees.headers and amended.get("address"):
        original = f"{amended['doc']}#{amended['address']}"
        out |= {original, trees.statement(key)}
    else:
        for row in trees.addresses.get((doc, path_of(key)), []):
            if row["since"] and row["since"] <= day:
                out |= {row["node"], trees.statement(row["node"])}
    out |= _wording(trees, key, day)
    for row in trees.relations.get("replaces", []):
        if doc_of(row["evidence"]) == doc and any(covers(k, path_of(key)) for k in row["value"].get("kept") or []):
            out.add(row["evidence"])
    return {k for k in out if k in trees.nodes}


def allowed_computed(turn: dict, trees: Trees) -> list[str]:
    """The nodes a turn's answer may cite: the nodes written for it and their parents, and the nodes the answering code
    adds for its required nodes along one step of the usable relations (with those nodes' parents), and the statements
    that worded each of these lines at the date (an opening line is quoted as worded then); never a near-duplicate of a
    required node that was not written, never a node the answer may not use (a form, a text outside the knowledge base)."""
    day = turn.get("as_of") or turn.get("ask_date") or common.TODAY
    required = [k for k in turn.get("required_nodes", []) if k in trees.nodes]
    authored = required + [k for k in turn.get("allowed_nodes", []) if k in trees.nodes]
    out = set(authored)
    for key in authored:
        out |= set(trees.ancestors(key, day))
    for key in required:
        opening = any(other != key and covers(key, other) for other in authored)
        for related in _related(trees, key, day, opening):
            out |= {related, *trees.ancestors(related, day)}
    for key in list(out):
        out |= _wording(trees, key, day)
    for key in turn.get("required_nodes", []):
        out -= trees.near(key) - set(authored)
    return sorted(k for k in out if trees.nodes[k]["answer_use"] not in UNUSABLE)


# --- the checks ----------------------------------------------------------------------------------------------------------


def _iso(value: str) -> bool:
    try:
        date.fromisoformat(value)
        return True
    except (TypeError, ValueError):
        return False


def _facts(trees: Trees, keys: list[str]) -> tuple[list[tuple], set[tuple]]:
    """The facts of the required nodes and of their opening lines, and the value-unit pairs of their text."""
    facts, pairs = [], set()
    for key in keys:
        node = trees.nodes[key]
        parent = trees.nodes.get(node["parent"])
        for f in [*node["facts"], *((parent or {}).get("facts") or [])]:
            facts.extend(common.fact_pairs([f]))
        pairs |= common.pairs(node["text"])
    return facts, pairs


def _fact_problems(qid: str, n: int, turn: dict, trees: Trees, required: list[str]) -> list[dict]:
    out = []
    facts, text_pairs = _facts(trees, required)
    wanted = []
    for raw in turn.get("required_facts") or []:
        try:
            wanted.append(common.fact(raw))
        except ValueError:
            out.append(problem(qid, n, "fact_unreadable", raw))
    for values, unit, who in wanted:
        frames = [f for f in facts if f[0] == values and f[1] == unit]
        if who:
            if not any(f[2] == who for f in frames):
                out.append(
                    problem(
                        qid,
                        n,
                        "fact_applies_to_mismatch" if frames or (values, unit) in text_pairs else "fact_missing",
                        f"{values} {unit}, {who}",
                    )
                )
        elif not frames and (values, unit) not in text_pairs:
            out.append(problem(qid, n, "fact_missing", f"{values} {unit}"))
        elif any(f[2] for f in frames) and len({f[2] for f in facts if f[1] == unit} - {""}) > 1:
            out.append(problem(qid, n, "fact_needs_applies_to", f"{values} {unit}"))
    for raw in turn.get("forbidden_facts") or []:
        try:
            forbidden = common.fact(raw)
        except ValueError:
            out.append(problem(qid, n, "fact_unreadable", raw))
            continue
        if forbidden in wanted:
            out.append(problem(qid, n, "forbidden_is_required", raw))
    return out


def deferred_part(trees: Trees, key: str, required: list[str], day: str) -> bool:
    """Whether a node in force only in part has that part deferred past the day by an effect rule whose clause the turn
    also requires (a question about the deferred part is then 'not in force')."""
    if trees.status(key, day) != "partial":
        return False
    return any(
        rule["key"] in required and (rule["start"] or "") > day and any(covers(outer, key) for outer in [*rule["part"], *rule["whole"]])
        for rule in trees.rules
    )


def turn_problems(qid: str, n: int, turn: dict, trees: Trees) -> list[dict]:
    out = []
    expected = turn.get("expected")
    if expected not in common.BEHAVIOUR_NAMES:
        out.append(problem(qid, n, "expected_unknown", str(expected)))
    ask, day = turn.get("ask_date") or "", turn.get("as_of") or ""
    if not ask:
        out.append(problem(qid, n, "no_ask_date"))
    elif not _iso(ask):
        out.append(problem(qid, n, "bad_date", ask))
    if not _iso(day):
        out.append(problem(qid, n, "bad_date", f"as_of {day}"))
        day = ask if _iso(ask) else common.TODAY
    if turn.get("as_of_kind") not in common.DATE_KIND_NAMES:
        out.append(problem(qid, n, "as_of_kind_unknown", str(turn.get("as_of_kind"))))
    required, allowed = list(turn.get("required_nodes") or []), list(turn.get("allowed_nodes") or [])
    missing = [k for k in required + allowed if k not in trees.nodes]
    out += [problem(qid, n, "node_missing", k) for k in missing]
    required = [k for k in required if k in trees.nodes]
    listed = set(required) | {k for k in allowed if k in trees.nodes}
    allowed_set = set(allowed_computed(turn, trees))
    out += [problem(qid, n, "required_not_allowed", k) for k in required if k not in allowed_set]
    for quote in turn.get("quotes") or []:
        key, words = quote.get("node", ""), common.norm(quote.get("text", ""))
        if key not in trees.nodes:
            out.append(problem(qid, n, "node_missing", key))
        elif key not in listed:
            out.append(problem(qid, n, "quote_node_not_listed", key))
        elif not words or words not in common.norm(trees.nodes[key]["text"]):
            elsewhere = words and any(words in common.norm(trees.nodes[k]["text"]) for k in listed if k != key)
            out.append(problem(qid, n, "quote_other_node" if elsewhere else "quote_not_verbatim", key))
    if expected in ANSWERS:
        for key in required:
            if trees.status(key, day) in NOT_APPLIED:
                out.append(problem(qid, n, "not_in_force_at_date", f"{key} {trees.status(key, day)} {day}"))
            elif not trees.nodes[key]["quoted"]:
                held, _code = trees.resolve(doc_of(key), path_of(key), day)
                if held != key:
                    out.append(problem(qid, n, "node_replaced_at_date", f"{key} -> {held} {day}"))
    if (
        expected == "not_in_force"
        and required
        and all(trees.status(k, day) not in NOT_APPLIED and not deferred_part(trees, k, required, day) for k in required)
    ):
        out.append(problem(qid, n, "expected_not_in_force_but_in_force", day))
    if expected in ("refuse",) and required:
        out.append(problem(qid, n, "refuse_has_nodes"))
    if expected == "ask_subject":
        options = [common.norm(o) for o in turn.get("options") or []]
        if required:
            out.append(problem(qid, n, "ask_back_has_nodes"))
        if len(options) < 2 or any(o not in trees.subjects for o in options):
            out.append(problem(qid, n, "ask_back_options", "; ".join(o for o in options if o not in trees.subjects)))
    out += _fact_problems(qid, n, turn, trees, required)
    for kind in turn.get("required_notes") or []:
        if kind not in common.NOTE_KINDS:
            out.append(problem(qid, n, "note_kind_unknown", kind))
        elif kind in common.NODE_NOTES and not any(common.NODE_NOTES[kind] in trees.note_kinds(k) for k in required):
            out.append(problem(qid, n, "note_not_on_node", kind))
    return out


def other_date(row: dict) -> bool:
    return any(t.get("ask_date") != common.TODAY or t.get("as_of") != t.get("ask_date") for t in row["turns"])


def colloquial(row: dict) -> bool:
    return row.get("group") == common.GROUP_COLLOQUIAL or "colloquial" in (row.get("tags") or [])


def row_problems(row: dict, trees: Trees, overlap_limit: float, stats: dict) -> list[dict]:
    qid, turns, out = row.get("id", "?"), row.get("turns") or [], []
    if not turns:
        return [problem(qid, 0, "no_turns")]
    for n, turn in enumerate(turns, 1):
        out += turn_problems(qid, n, turn, trees)
    group, last = row.get("group"), turns[-1].get("expected")
    if group == common.GROUP_CASE and (last != "answer" or any(t.get("expected") == "refuse" for t in turns)):
        out.append(problem(qid, len(turns), "group_behaviour", "answer"))
    if group in (common.GROUP_ARTICLE_52, common.GROUP_OUTSIDE) and last != "refuse":
        out.append(problem(qid, len(turns), "group_behaviour", "refuse"))
    if group == common.GROUP_PICTURE_OR_FORM:
        if last == "answer" and "image_not_ingested" not in (turns[-1].get("required_notes") or []):
            out.append(problem(qid, len(turns), "group_note_missing", "image_not_ingested"))
        elif last not in ("answer", "refuse"):
            out.append(problem(qid, len(turns), "group_behaviour", "answer | refuse"))
    tags = set(row.get("tags") or [])
    out += [problem(qid, 0, "tag_unknown", t) for t in tags - set(common.TAGS)]
    if "multi_turn" in tags and len(turns) < 2 or "other_date" in tags and not other_date(row):
        out.append(problem(qid, 0, "tag_mismatch"))
    if colloquial(row):
        value = max(
            (
                common.overlap(t.get("question", ""), trees.nodes[k]["text"])
                for t in turns
                for k in t.get("required_nodes") or []
                if k in trees.nodes
            ),
            default=0.0,
        )
        stats["overlap"][qid] = round(value, 3)
        if value > overlap_limit:
            out.append(problem(qid, 1, "overlap_too_high", f"{value:.2f} > {overlap_limit}"))
    return out


def quota_problems(rows: list[dict]) -> list[dict]:
    total = len(rows) or 1
    counts = {
        "quota_colloquial": sum(colloquial(r) for r in rows),
        "quota_multi_turn": sum(len(r["turns"]) > 1 for r in rows),
        "quota_other_date": sum(other_date(r) for r in rows),
        "quota_refuse_ask": sum(any(t.get("expected") in ("refuse", "ask_subject") for t in r["turns"]) for r in rows),
    }
    out = []
    for code, limit, side in QUOTAS:
        share = counts[code] / total
        if (side == "min" and share < limit) or (side == "max" and share > limit):
            out.append(
                problem(
                    "*", 0, code, f"{counts[code]}/{len(rows)} = {share:.0%}, {'ít nhất' if side == 'min' else 'nhiều nhất'} {limit:.0%}"
                )
            )
    return out


def pair_problems(rows: list[dict], trees: Trees) -> list[dict]:
    """The Nghị định 238 group: each amended content asked before and after the day it changed, the question after it
    citing the new wording (and, for a phrase edit, the amending statement too)."""
    out, by_address = [], defaultdict(list)
    for row in rows:
        if row.get("group") != common.GROUP_238:
            continue
        turn = row["turns"][-1]
        day = turn.get("as_of") or common.TODAY
        required = [k for k in turn.get("required_nodes") or [] if k in trees.nodes]
        addresses = frozenset(a for k in required if (a := trees.original_address(k)) and a[0] != "238/2026/NĐ-CP")
        if not addresses:
            out.append(problem(row["id"], len(row["turns"]), "pair_238_incomplete", "không có địa chỉ được sửa"))
            continue
        by_address[addresses].append((row, day < common.AMENDED_ON))
        for key in required:
            node = trees.nodes[key]
            if day < common.AMENDED_ON and node["quoted"]:
                out.append(problem(row["id"], len(row["turns"]), "pair_238_amended_before", key))
            if day >= common.AMENDED_ON and not node["quoted"]:
                held, _code = trees.resolve(doc_of(key), path_of(key), day)
                if held and held != key:
                    out.append(problem(row["id"], len(row["turns"]), "pair_238_original_after", f"{key} -> {held}"))
                for edit in trees.relations.get("phrase_edit", []):
                    if (edit["value"].get("target") or edit["target"]) == key and edit["evidence"] not in required:
                        out.append(problem(row["id"], len(row["turns"]), "phrase_edit_source_missing", edit["evidence"]))
    for members in by_address.values():
        if len({before for _row, before in members}) < 2:
            out += [problem(r["id"], len(r["turns"]), "pair_238_incomplete", "thiếu câu trước hoặc sau 15/8/2026") for r, _b in members]
    return out


def deferred_to(trees: Trees, key: str, milestone: str) -> bool:
    """Whether a node is deferred to a milestone: its effect changes on that day, or an effect rule starting that day
    names it (a rule that also depends on another law leaves the node's effect unchanged on the day)."""
    if any(since == milestone for since, _s in trees.nodes[key]["effect"]):
        return True
    return any(rule["start"] == milestone and (key in rule["part"] or any(covers(w, key) for w in rule["whole"])) for rule in trees.rules)


def milestone_problems(rows: list[dict], trees: Trees) -> list[dict]:
    """The effect group: a question before and one after each deferred milestone, about a node deferred to it."""
    out = []
    group = [r for r in rows if r.get("group") == common.GROUP_EFFECT_168]
    for milestone in common.MILESTONES:
        before = after = False
        for row in group:
            for n, turn in enumerate(row["turns"], 1):
                deferred = [k for k in turn.get("required_nodes") or [] if k in trees.nodes and deferred_to(trees, k, milestone)]
                if not deferred:
                    continue
                if (turn.get("as_of") or "") < milestone:
                    before = True
                    if turn.get("expected") not in ("not_in_force", "answer_conditional"):
                        out.append(problem(row["id"], n, "milestone_before_behaviour", milestone))
                else:
                    after = True
        if not (before and after):
            out.append(problem("*", 0, "milestone_pair_missing", milestone))
    return out


def check(
    rows: list[dict], trees: Trees, *, shares: dict | None = None, set_checks: bool = False, overlap_limit: float = OVERLAP_LIMIT
) -> tuple[list[dict], dict]:
    """Every problem of a gold set, and its counts (questions per group, overlaps of everyday-words questions)."""
    stats: dict = {"overlap": {}, "groups": defaultdict(int)}
    out: list[dict] = []
    seen_ids, seen_questions = set(), {}
    for row in rows:
        qid = row.get("id", "?")
        if qid in seen_ids:
            out.append(problem(qid, 0, "duplicate_id"))
        seen_ids.add(qid)
        stats["groups"][row.get("group", "")] += 1
        out += row_problems(row, trees, overlap_limit, stats)
        first = common.question_key((row.get("turns") or [{}])[0].get("question", ""))
        if first in seen_questions:
            out.append(problem(qid, 1, "duplicate_question", seen_questions[first]))
        seen_questions.setdefault(first, qid)
    out += pair_problems(rows, trees)
    if shares is not None:
        for group in stats["groups"]:
            if group not in common.SHARES:
                out.append(problem("*", 0, "group_unknown", group))
        for group, target in shares.items():
            if stats["groups"].get(group, 0) != target:
                out.append(problem("*", 0, "group_count", f"{group}: {stats['groups'].get(group, 0)} / {target}"))
    if set_checks:
        out += quota_problems(rows)
        out += milestone_problems(rows, trees)
    return out, stats


# --- the files -----------------------------------------------------------------------------------------------------------


def read_rows(path: Path) -> list[dict]:
    path = Path(path)
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return json.loads(path.read_text(encoding="utf-8"))["questions"]


def write_rows(path: Path, rows: list[dict]) -> None:
    Path(path).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def turn_computed(turn: dict, trees: Trees) -> dict:
    """What the grader needs for one turn, in node keys only: the nodes it may cite, the near-duplicates of its required
    nodes (citing one is "wrong subject", not "wrong source"), and for each node it may cite whose phrases an amending
    statement edits, those statements (an answer quoting the merged wording must cite them too)."""
    allowed = allowed_computed(turn, trees)
    near = sorted({k for key in turn.get("required_nodes") or [] for k in trees.near(key)} - set(allowed))
    edits: dict[str, set[str]] = defaultdict(set)
    for row in trees.relations.get("phrase_edit", []):
        target = row["value"].get("target") or row["target"]
        if target in allowed:
            edits[target].add(row["evidence"])
    return {"allowed_computed": allowed, "near_duplicates": near, "phrase_edits": {k: sorted(v) for k, v in sorted(edits.items())}}


def computed(rows: list[dict], trees: Trees, gold_sha256: str, gold_name: str) -> dict:
    return {
        "format": FORMAT,
        "gold": gold_name,
        "gold_sha256": gold_sha256,
        "dataset_id": trees.dataset_id,
        "kb_revision": trees.kb_revision,
        "revision_status": trees.revision_status,
        "turns": {f"{r['id']}#{n}": turn_computed(t, trees) for r in rows for n, t in enumerate(r["turns"], 1)},
    }


def referenced(rows: list[dict], trees: Trees) -> dict[str, set[str]]:
    """The nodes each question names or may cite."""
    out: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        for turn in row["turns"]:
            out[row["id"]] |= set(turn.get("required_nodes") or []) | set(turn.get("allowed_nodes") or [])
            out[row["id"]] |= {q.get("node", "") for q in turn.get("quotes") or []} | set(allowed_computed(turn, trees))
    return out


def snapshot(rows: list[dict], trees: Trees) -> dict:
    """The text and facts of every node the set refers to, as approved (tree-at-approval.json)."""
    keys = sorted({k for keys in referenced(rows, trees).values() for k in keys if k in trees.nodes})
    return {
        "format": FORMAT,
        "dataset_id": trees.dataset_id,
        "kb_revision": trees.kb_revision,
        "versions": {doc: header["version"] for doc, header in trees.headers.items()},
        "nodes": {k: {"text": trees.nodes[k]["text"], "facts": trees.nodes[k]["facts"]} for k in keys},
    }


def source_stamp(trees: Trees) -> dict:
    return {
        doc: {
            "version_id": h["version"]["id"],
            "sources": [{"path": s["path"], "sha256": s["sha256"]} for s in h["version"]["sources"]],
            "corrections_sha256": h["version"]["corrections_sha256"],
        }
        for doc, h in sorted(trees.headers.items())
    }


def source_problems(approved: dict, rows: list[dict], trees: Trees, at_approval: Path) -> list[dict]:
    """The questions whose nodes changed since the set was approved, when the sources changed."""
    stamp, now = approved.get("sources") or {}, source_stamp(trees)
    changed_docs = [
        doc
        for doc in now
        if {k: v for k, v in (stamp.get(doc) or {}).items() if k != "version_id"}
        != {k: v for k, v in now[doc].items() if k != "version_id"}
    ]
    if not changed_docs:
        return []
    if not at_approval.exists():
        return [problem("*", 0, "sources_changed", f"{', '.join(changed_docs)}; thiếu {at_approval.name}")]
    before = json.loads(at_approval.read_text(encoding="utf-8"))["nodes"]
    out = []
    for qid, keys in referenced(rows, trees).items():
        moved = sorted(
            k
            for k in keys
            if k in before
            and (k not in trees.nodes or before[k]["text"] != trees.nodes[k]["text"] or before[k]["facts"] != trees.nodes[k]["facts"])
        )
        if moved:
            out.append(problem(qid, 0, "sources_changed", ", ".join(moved)))
    return out or [problem("*", 0, "sources_changed_confirm", f"{', '.join(changed_docs)}: không câu nào có nút đổi; ghi lại dấu nguồn")]


# --- the sealed workbook -------------------------------------------------------------------------------------------------

SEALED_SHEET = "Câu niêm phong"
SHARE_SHEET = "Phân bổ"


def _cell_date(value) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = common.norm(str(value or ""))
    if len(text) == 10 and text[2] == "/" and text[5] == "/":
        return f"{text[6:]}-{text[3:5]}-{text[:2]}"
    return text


def _lines(value) -> list[str]:
    return [common.norm(line) for line in str(value or "").splitlines() if common.norm(line)]


def load_sealed(path: Path, trees: Trees) -> tuple[list[dict], dict[tuple[str, int], int], list[tuple[int, str]], dict[str, int]]:
    """The questions of the sealed workbook, the workbook row of each turn, the row problems found while reading it (an
    address that names no node), and the share of each group written on its second sheet."""
    import openpyxl

    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = book[SEALED_SHEET]
    grid = list(ws.iter_rows(values_only=True))
    head = [str(c or "").strip() for c in grid[0]]
    col = {name: head.index(name) for name in head if name}
    turns: dict[str, list[tuple[int, int, dict, str]]] = defaultdict(list)
    where: dict[tuple[str, int], int] = {}
    read_problems: list[tuple[int, str]] = []
    for r, values in enumerate(grid[2:], 3):

        def cell(name, values=values):
            return values[col[name]] if name in col and col[name] < len(values) else None

        qid = common.norm(str(cell("Mã câu") or ""))
        if not qid:
            continue
        try:
            n = int(cell("Lượt") or 1)
        except (TypeError, ValueError):
            read_problems.append((r, "bad_turn"))
            continue
        ask, day = _cell_date(cell("Ngày hỏi")), _cell_date(cell("Mốc ngày áp dụng"))
        resolve_day = day if _iso(day) else (ask if _iso(ask) else common.TODAY)
        nodes = {}
        for field, column in (("required_nodes", "Nguồn bắt buộc"), ("allowed_nodes", "Nguồn được phép thêm")):
            nodes[field] = []
            for line in _lines(cell(column)):
                key, code = trees.address(line, resolve_day)
                if key:
                    nodes[field].append(key)
                else:
                    read_problems.append((r, code or "address_unknown"))
        notes = {common.norm(v): k for k, v in common.NOTE_NAMES.items()}
        turn = {
            "question": common.norm(str(cell("Câu hỏi") or "")),
            "ask_date": ask,
            "expected": common.BEHAVIOURS.get(
                common.norm(str(cell("Hành vi mong đợi") or "")).lower(), str(cell("Hành vi mong đợi") or "")
            ),
            "as_of": day,
            "as_of_kind": common.DATE_KINDS.get(common.norm(str(cell("Loại mốc") or "")).lower(), ""),
            **nodes,
            "quotes": [],
            "required_facts": _lines(cell("Ý bắt buộc")),
            "forbidden_facts": _lines(cell("Ý cấm")),
            "required_notes": [notes.get(line.lower(), line) for line in _lines(cell("Ghi chú bắt buộc"))],
            "options": _lines(cell("Lựa chọn khi hỏi lại")),
        }
        colloquial_mark = common.norm(str(cell("Nói thường ngày") or "")).lower() in ("có", "x", "co")
        turns[qid].append((n, r, turn, common.norm(str(cell("Nhóm") or ""))))
        if colloquial_mark:
            turns[qid][-1][2]["_colloquial"] = True
    rows = []
    for qid, items in turns.items():
        items.sort(key=lambda item: item[0])
        tags = ["colloquial"] if any(t.pop("_colloquial", False) for _n, _r, t, _g in items) else []
        rows.append({"id": qid, "group": items[0][3], "part": "sealed", "tags": tags, "turns": [t for _n, _r, t, _g in items]})
        for index, (_n, r, _t, _g) in enumerate(items, 1):
            where[(qid, index)] = r
    shares: dict[str, int] = {}
    if SHARE_SHEET in book.sheetnames:
        for values in book[SHARE_SHEET].iter_rows(min_row=2, values_only=True):
            name = common.norm(str(values[0] or "")) if values else ""
            if name in common.SHARES and len(values) > 2 and isinstance(values[2], (int, float)):
                shares[name] = int(values[2])
    return rows, where, read_problems, shares


def run_sealed(path: Path, trees: Trees, set_checks: bool, overlap_limit: float) -> int:
    """Check the sealed workbook: only row numbers and problem codes are printed."""
    try:
        rows, where, read_problems, shares = load_sealed(path, trees)
        problems, _stats = check(rows, trees, shares=shares if set_checks else None, set_checks=set_checks, overlap_limit=overlap_limit)
    except Exception as exc:  # the message of an error may quote a cell
        print(f"cả file: unreadable_{type(exc).__name__.lower()}")
        return 1
    groups = list(common.SHARES)
    lines = {f"dòng {r}: {code}" for r, code in read_problems}
    for p in problems:
        if p["id"] == "*":
            name = p["detail"].split(":", 1)[0]
            lines.add(
                f"nhóm {groups.index(name) + 1}: {p['code']}" if p["code"] == "group_count" and name in groups else f"cả file: {p['code']}"
            )
        else:
            lines.add(f"dòng {where.get((p['id'], max(p['turn'], 1)), 0)}: {p['code']}")
    for line in sorted(lines, key=lambda s: (not s.startswith("dòng"), int(s.split()[1].rstrip(":")) if s[0] in "dn" else 0, s)):
        print(line)
    print(f"{len(where)} dòng, {len(rows)} câu, {len(lines)} lỗi")
    if lines:
        return 1
    beside = path.with_name(path.stem + ".computed.json")
    data = {
        "format": FORMAT,
        "sealed_sha256": common.sha256_file(path),
        "dataset_id": trees.dataset_id,
        "kb_revision": trees.kb_revision,
        "turns": {
            f"{r['id']}#{n}": {"required_nodes": t["required_nodes"], "allowed_nodes": t["allowed_nodes"], **turn_computed(t, trees)}
            for r in rows
            for n, t in enumerate(r["turns"], 1)
        },
    }
    beside.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


# --- the command ---------------------------------------------------------------------------------------------------------


def default_shares(part: str) -> dict[str, int]:
    share = common.open_share if part == "open" else common.sealed_share
    return {name: share(total) for name, total in common.SHARES.items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("gold", nargs="?", type=Path)
    parser.add_argument("--trees", type=Path, required=True)
    parser.add_argument("--sealed", type=Path)
    parser.add_argument("--computed-out", type=Path)
    parser.add_argument("--at-approval", type=Path)
    parser.add_argument("--shares", type=Path, help="JSON {group: count} replacing the proposed share of each group")
    parser.add_argument("--no-set-checks", action="store_true", help="check a part of the set: no group counts, quotas or milestones")
    parser.add_argument("--overlap", type=float, default=OVERLAP_LIMIT)
    args = parser.parse_args(argv)
    trees = Trees.load(args.trees)
    if args.sealed:
        return run_sealed(args.sealed, trees, not args.no_set_checks, args.overlap)
    if args.gold is None:
        parser.error("cần GOLD hoặc --sealed")
    rows = read_rows(args.gold)
    shares = (
        None if args.no_set_checks else (json.loads(args.shares.read_text(encoding="utf-8")) if args.shares else default_shares("open"))
    )
    problems, stats = check(rows, trees, shares=shares, set_checks=not args.no_set_checks, overlap_limit=args.overlap)
    if args.gold.suffix == ".json":
        approved = json.loads(args.gold.read_text(encoding="utf-8"))
        problems += source_problems(approved, rows, trees, args.at_approval or args.gold.with_name(common.AT_APPROVAL))
    for p in problems:
        where = p["id"] if p["id"] == "*" else f"{p['id']}#{p['turn']}"
        print(f"{where}: {p['code']}" + (f" ({p['detail']})" if p["detail"] else ""))
    if stats["overlap"]:
        values = sorted(stats["overlap"].values())
        middle = values[len(values) // 2]
        print(f"độ trùng từ của {len(values)} câu nói thường ngày: thấp nhất {values[0]}, trung vị {middle}, cao nhất {values[-1]}")
    for group, count in sorted(stats["groups"].items()):
        target = (shares or {}).get(group)
        print(f"  {count}{f' / {target}' if target is not None else ''}  {group}")
    turns = sum(len(r["turns"]) for r in rows)
    kb = f"kho {trees.dataset_id} phiên bản {trees.kb_revision}, {trees.revision_status}"
    print(f"{len(rows)} câu, {turns} lượt, {len(problems)} lỗi ({kb})")
    if problems:
        return 1
    name = "gold-open-computed.json" if args.gold.name.startswith("gold-open") else f"{args.gold.stem}.computed.json"
    out = args.computed_out or args.gold.with_name(name)
    data = computed(rows, trees, common.sha256_file(args.gold), args.gold.name)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"đã ghi {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
