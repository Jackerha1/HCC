"""Grade the legal chatflow with the assistant of a terminal session standing in for its models (no model provider call).

The test app's chatflow asks three models: one reads the question (understand), one ranks the search candidates
(rerank), one writes the claims (compose). This script plays the chatflow's steps in the pilot backend's own process, as
the app does (search, then verify and finalize for a found answer), and reads what each model returns from files the
session writes after reading what the previous stage printed:

    <run>/understand.json  {"MO-001#1": {"standalone": "…", "legal_query": "…", "date": "", "subject": ""}}
    <run>/picks.json       {"MO-001#1": ["168#D6.K9.b", …]}   best first; [] when no candidate answers the question
    <run>/claims.json      {"MO-001#1": {"claims": [{"text": "…", "refs": ["168#D6.K9.b"]}]}}

A claim names the nodes it rests on by key; the run turns each key into the evidence number the compose model sees
("N1"), so a claim keeps its node when the evidence list of a turn changes. A key the evidence does not hold is passed
as written, and the verifier refuses it (unknown_reference); an evidence number ("N2") is passed as written too.

Retrieval: the full-text leg (BM25 in the local Weaviate) always gives candidates. The semantic leg needs each query's
vector: with CLI_VECTORS naming a file of them ({query: vector}, written by legal-embed-queries.py with the knowledge
base's embedding model run on this machine), it searches the local Weaviate too and the candidates are both legs, as the
app's hybrid search; without it, only the full-text leg. A query with no vector in the file stops the run. A pick
outside the candidates of a query is not returned for it: a reranker only ranks what it is given.

    cd HCC && bash pilot-stack/pilot-stack.sh manage shell -c "exec(open('../HCC/scripts/legal-cli-eval.py').read())"
    env: CLI_STAGE=pool|run  CLI_RUN=<run folder>  CLI_GOLD=<gold file>  [CLI_VECTORS=<vectors>]  [CLI_ONLY=MO-001,MO-002]

pool: every turn's search queries and candidates (pools.json, and pools.txt to read); run: the whole chatflow, the
evidence each found turn gives the compose model (evidence.txt) and the grader of run-legal-eval.py over it (results-*.json
in the run folder), with each found turn's evidence items (evidence.json) and every claim the verifier did not pass
(claim-checks.json). Everything runs in one transaction rolled back at the end: no trace or message is kept.
"""

import importlib.util
import json
import os
import re
import uuid
from pathlib import Path

from django.db import transaction

from apps.datasets.models import ChildChunk
from apps.legal import answer, retrieval, trace, verification
from apps.retrieval import search as retrieval_search
from apps.retrieval.search import Hit
from apps.vdb import weaviate

HCC = Path(os.environ.get("CLI_HCC") or Path.cwd().parent / "HCC")  # the manage shell runs in HCC-BE, next to HCC
STATE = json.loads((HCC / "chatflow-legal" / "state.json").read_text(encoding="utf-8"))
RUN = Path(os.environ.get("CLI_RUN") or HCC / "eval" / "gold-legal" / "cli-run")
GOLD = Path(os.environ.get("CLI_GOLD") or HCC / "eval" / "gold-legal" / "gold-open-approved.json")
STAGE = os.environ.get("CLI_STAGE", "pool")
ONLY = {x.strip() for x in os.environ.get("CLI_ONLY", "").split(",") if x.strip()}
VECTORS = json.loads(Path(os.environ["CLI_VECTORS"]).read_text(encoding="utf-8")) if os.environ.get("CLI_VECTORS") else None
MODEL, PROVIDER = "claude-opus-5-5 (phiên CLI thay mô hình)", "cli"
SHORT = {"168#": "168/2024/NĐ-CP#", "108#": "108/2026/TT-BCA#", "238#": "238/2026/NĐ-CP#"}
TEXT_WIDTH = 110


def long_key(key: str) -> str:
    for short, full in SHORT.items():
        if key.startswith(short):
            return full + key[len(short):]
    return key


def short_key(key: str) -> str:
    for short, full in SHORT.items():
        if key.startswith(full):
            return short + key[len(full):]
    return key


def load(name: str) -> dict:
    path = RUN / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def gold_rows() -> list[dict]:
    if GOLD.suffix == ".jsonl":
        rows = [json.loads(line) for line in GOLD.read_text(encoding="utf-8").splitlines() if line.strip()]
    else:
        rows = json.loads(GOLD.read_text(encoding="utf-8"))["questions"]
    return [r for r in rows if not ONLY or r["id"] in ONLY]


class Pools:
    """The candidates of each query (full-text, and semantic when the query's vector is given), as node keys (the hits of
    one chunk map to its node)."""

    def __init__(self, view):
        self.view = view
        self.calls: list[tuple[str, list[str]]] = []

    def candidates(self, dataset, query: str, top_k: int, document_ids) -> list[str]:
        legs = [retrieval._nodes_of_hits(self.view, retrieval_search._full_text(dataset, query, top_k, document_ids))]
        if VECTORS is not None:
            if query not in VECTORS:
                raise SystemExit(f"câu truy vấn chưa có vector (chạy lại legal-embed-queries.py): {query}")
            rows = weaviate.search_vector(weaviate.class_name(dataset), VECTORS[query], top_k, document_ids)
            hits = [
                Hit(r["properties"].get("doc_id") or r["id"], r["properties"].get("text", ""), 1 - float(r["distance"]),
                    r["properties"].get("document_id", ""))
                for r in rows
            ]
            legs.append(retrieval._nodes_of_hits(self.view, retrieval_search._indexed_order(dataset, hits)))
        keys = _merge([k for k, _ in leg] for leg in legs)
        self.calls.append((query, keys))
        return keys


def hits_for(view, keys: list[str]) -> list[Hit]:
    """Hits for node keys, best first, as a reranker scores them (from 0.9 down by 0.01). A key is read in the version
    the revision holds (an older version of the act has the same keys, its chunks out of the index)."""
    from apps.legal.models import LegalNode

    versions = [v.id for v in view.versions.values()]
    nodes = dict(LegalNode.objects.filter(version_id__in=versions, key__in=keys).values_list("key", "chunk_id"))
    chunks = {c.id: c for c in ChildChunk.objects.filter(id__in=[i for i in nodes.values() if i])}
    out = []
    for i, key in enumerate(keys):
        chunk = chunks.get(nodes.get(key))
        if chunk is not None:
            score = round(0.9 - 0.01 * i, 4)
            out.append(Hit(node_id=chunk.index_node_id, text=chunk.content, score=score, document_id=str(chunk.document_id)))
    return out


class CliClient:
    """The chatflow of the test app, turn by turn, with the session's answers in place of the models."""

    def __init__(self, rows: list[dict]):
        from apps.datasets.models import Dataset

        self.dataset = Dataset.objects.get(id=STATE["dataset_id"])
        self.view = retrieval.View(self.dataset, retrieval._revision(self.dataset.id, "candidate"))
        self.understand, self.picks, self.claims = load("understand.json"), load("picks.json"), load("claims.json")
        self.keys = {}
        for row in rows:
            asked = []
            for n, turn in enumerate(row["turns"], 1):
                asked.append(turn["question"])
                self.keys[tuple(asked)] = f"{row['id']}#{n}"
        self.history: dict[str, list[str]] = {}
        self.pools: dict[str, dict] = {}
        self.evidence: dict[str, dict] = {}
        self.dropped: dict[str, list[str]] = {}
        self.checks: dict[str, list[dict]] = {}

    def turn(self, query: str, inputs: dict, conversation_id: str) -> dict:
        conversation_id = conversation_id or str(uuid.uuid4())
        earlier = self.history.setdefault(conversation_id, [])
        key = self.keys[(*earlier, query)]
        understanding = self.understand.get(key)
        pools = Pools(self.view)
        picked = [long_key(k) for k in self.picks.get(key, [])]
        in_pool: set[str] = set()

        def rerank(dataset, q, top_k, document_ids):
            pool = pools.candidates(dataset, q, top_k, document_ids)
            keys = set(pool)
            in_pool.update(k for k in picked if k in keys)
            return hits_for(self.view, [k for k in picked if k in keys]) if STAGE == "run" else []

        original = retrieval._retrieve
        retrieval._retrieve = rerank
        try:
            result = retrieval.search(
                STATE["dataset_id"], query, understanding=json.dumps(understanding, ensure_ascii=False) if understanding else "",
                ask_date=inputs.get("ask_date") or None, revision=inputs.get("kb_revision") or "candidate", history=list(earlier),
                invoke_from="service-api", tenant_id=STATE["tenant_id"], app_id=STATE["app_id"], run_id=key,
            )
        finally:
            retrieval._retrieve = original
        earlier.append(query)
        self.pools[key] = {"question": query, "ask_date": inputs.get("ask_date") or "", "queries": [q for q, _ in pools.calls],
                           "pool": _merge(keys for _, keys in pools.calls)}
        self.dropped[key] = [short_key(k) for k in picked if k not in in_pool]
        answer_text = result.direct_answer
        if result.status == "ask_subject":
            answer_text = result.ask_markdown
        elif result.status == "found":
            items = trace.read(result.trace_id, STATE["tenant_id"]).evidence or []
            self.evidence[key] = {"question": query, "understood_note": result.understood_note, "as_of_note": result.as_of_note,
                                  "evidence": result.evidence,
                                  "items": [{"n": f"N{i}", "key": short_key(item["key"]), "via": item.get("via"),
                                             "origin": short_key(item.get("origin") or ""), "required": bool(item.get("required")),
                                             "effect": item.get("effect")}
                                            for i, item in enumerate(items, 1)]}
            numbers = {item["key"]: item["n"] for item in self.evidence[key]["items"]}
            claims = (self.claims.get(key) or {}).get("claims") or []
            draft = json.dumps({"claims": [{**c, "refs": [numbers.get(r, r) for r in c.get("refs") or []]} for c in claims]},
                               ensure_ascii=False)
            verified = verification.verify(result.trace_id, draft, tenant_id=STATE["tenant_id"])
            self.checks[key] = [{"claim": c.index, "text": c.text, "status": c.status, "reasons": c.reasons} for c in verified.claims]
            answer_text = answer.finalize(result.trace_id, "", tenant_id=STATE["tenant_id"], model=MODEL, provider=PROVIDER).final
        row = trace.read(result.trace_id, STATE["tenant_id"])
        return {"query": query, "status": 200, "seconds": 0, "answer": answer_text, "conversation_id": conversation_id,
                "trace": trace.contract(row) if row is not None else None}


def _merge(lists) -> list[str]:
    """Candidates of several queries, interleaved by rank (best of each query first), each once."""
    lists = [list(x) for x in lists]
    out: list[str] = []
    for i in range(max((len(x) for x in lists), default=0)):
        for x in lists:
            if i < len(x) and x[i] not in out:
                out.append(x[i])
    return out


def node_line(view, key: str) -> str:
    node = view.nodes.get(key)
    text = re.sub(r"\s+", " ", (node.text if node is not None else "")).strip()
    return f"{short_key(key)} | {text[:TEXT_WIDTH]}{'…' if len(text) > TEXT_WIDTH else ''}"


def write_pools(client: CliClient) -> None:
    (RUN / "pools.json").write_text(json.dumps(client.pools, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    lines = []
    for key, item in client.pools.items():
        lines.append(f"## {key} [hỏi {item['ask_date']}] {item['question']}")
        lines += [f"q: {q}" for q in item["queries"]]
        lines += [f"{i:2} {node_line(client.view, k)}" for i, k in enumerate(item["pool"], 1)]
    (RUN / "pools.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_evidence(client: CliClient) -> None:
    lines = []
    for key, item in client.evidence.items():
        lines += [f"## {key} {item['question']}", item["understood_note"], item["as_of_note"], item["evidence"], ""]
    (RUN / "evidence.txt").write_text("\n".join(x for x in lines if x is not None) + "\n", encoding="utf-8")
    (RUN / "evidence.json").write_text(json.dumps({k: v["items"] for k, v in client.evidence.items()}, ensure_ascii=False, indent=1) + "\n",
                                       encoding="utf-8")
    checks = {k: v for k, v in client.checks.items() if any(c["status"] != "checked" for c in v)}
    (RUN / "claim-checks.json").write_text(json.dumps(checks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    dropped = {k: v for k, v in client.dropped.items() if v}
    (RUN / "dropped-picks.json").write_text(json.dumps(dropped, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    RUN.mkdir(parents=True, exist_ok=True)
    rows = gold_rows()
    client = CliClient(rows)
    spec = importlib.util.spec_from_file_location("run_legal_eval", HCC / "scripts" / "run-legal-eval.py")
    grader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(grader)
    with transaction.atomic():
        if STAGE == "pool":
            for row in rows:
                conversation = ""
                for turn in row["turns"]:
                    conversation = client.turn(turn["question"], {"ask_date": turn.get("ask_date") or "", "kb_revision": "candidate"},
                                               conversation)["conversation_id"]
            write_pools(client)
            print(f"pool: {len(client.pools)} lượt; {RUN / 'pools.txt'}")
        else:
            argv = ["--gold", str(GOLD), "--out", str(RUN), "--repeat", "1", "--state", str(HCC / "chatflow-legal" / "state.json")]
            if ONLY:
                argv += ["--only", ",".join(sorted(ONLY))]
            code = grader.main(argv, client_factory=lambda user: client)
            write_evidence(client)
            print(f"run: exit {code}; {RUN / 'evidence.txt'}")
        transaction.set_rollback(True)


main()
