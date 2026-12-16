"""Checks of the legal chatflow graph and its deploy guard, without HCC or a model.

usage: python3 -I test-legal-chatflow.py      (prints one line per check, exits 1 when one fails)
"""

import importlib.util
import json
import pathlib
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
REAL_KB = "c996d17c-dbf7-47ee-a316-49932bba2ca3"
REAL_APPS = ("860ac60f-c62d-4302-9a49-bd35b12b3371", "8acfa7d5-7e4d-41fd-bdcd-ead596204f7e")
FAILED = []


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check(name, ok, detail=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + (f": {detail}" if detail and not ok else ""))
    if not ok:
        FAILED.append(name)


def run(name, fn):
    try:
        fn()
    except Exception as exc:  # a broken check is a failed check
        check(name, False, f"{type(exc).__name__}: {exc}")


builder = load("builder", "build-legal-chatflow.py")
deployer = load("deployer", "deploy-legal-chatflow.py")
STATE = json.loads((HERE / "state.json").read_text(encoding="utf-8"))


def graph(with_judge=False):
    payload = builder.build({**STATE, "with_judge": with_judge})
    return payload, {n["id"]: n["data"] for n in payload["graph"]["nodes"]}, payload["graph"]["edges"]


def targets(edges, source, handle=None):
    return [e["target"] for e in edges if e["source"] == source and (handle is None or e["sourceHandle"] == handle)]


def tool(nodes, name):
    return next(d for d in nodes.values() if d["type"] == "tool" and d["tool_name"] == name)


def param(data, name):
    return data["tool_parameters"][name]["value"]


def test_graph_shape():
    _payload, nodes, edges = graph()
    expected = {"start", "understand", "search", "route", "compose", "verify", "finalize", "answer", "ask", "not_in_force",
                "refuse", "finalize_fallback", "answer_fallback", "error"}
    check("graph: the nodes of the plan", set(nodes) == expected, str(sorted(set(nodes) ^ expected)))
    check("graph: every edge joins two nodes", all(e["source"] in nodes and e["target"] in nodes for e in edges))
    chain = [("start", "understand"), ("understand", "search"), ("search", "route"), ("compose", "verify"), ("verify", "finalize"),
             ("finalize", "answer")]
    check("graph: the main chain", all(b in targets(edges, a, "source") for a, b in chain), str(edges))
    route = {case["case_id"]: case["conditions"][0]["value"] for case in nodes["route"]["cases"]}
    branches = {value: targets(edges, "route", case) for case, value in route.items()}
    check("graph: the branch on status", branches == {"found": ["compose"], "ask_subject": ["ask"], "not_in_force": ["not_in_force"]}
          and targets(edges, "route", "false") == ["refuse"], str(branches))
    ends = {n for n, d in nodes.items() if d["type"] == "answer"}

    def reaches_answer(node, seen=()):
        if node in ends:
            return True
        nexts = targets(edges, node)
        return bool(nexts) and all(reaches_answer(t, (*seen, node)) for t in nexts if t not in seen)

    check("graph: every branch ends in an answer node", all(reaches_answer(n) for n in nodes))


def test_no_code_nodes():
    _payload, nodes, _edges = graph(with_judge=True)
    check("graph: no code node", not [n for n, d in nodes.items() if d["type"] == "code"])


def test_tools_point_to_test_kb():
    payload, nodes, _edges = graph(with_judge=True)
    tools = [d for d in nodes.values() if d["type"] == "tool"]
    check("tools: four legal tool nodes", len(tools) == 4 and all(d["provider_id"] == "legal" and d["provider_type"] == "builtin" for d in tools))
    check("tools: the dataset comes from state.json", param(tool(nodes, "search"), "dataset_id") == STATE["dataset_id"])
    check("tools: the real knowledge base is nowhere in the graph", REAL_KB not in json.dumps(payload))
    try:
        builder.build({**STATE, "dataset_id": REAL_KB})
        check("tools: building on the real knowledge base is refused", False)
    except SystemExit:
        check("tools: building on the real knowledge base is refused", True)


def test_trace_id_is_chained():
    _payload, nodes, _edges = graph(with_judge=True)
    search = tool(nodes, "search")
    check("search: understanding is the text of the understanding node", param(search, "understanding") == "{{#understand.text#}}")
    check("search: question is sys.query", param(search, "question") == "{{#sys.query#}}")
    check("search: ask date and revision from the start node", param(search, "ask_date") == "{{#start.ask_date#}}"
          and param(search, "revision") == "{{#start.kb_revision#}}")
    check("search: run and conversation ids", param(search, "run_id") == "{{#sys.workflow_run_id#}}"
          and param(search, "conversation_id") == "{{#sys.conversation_id#}}")
    for node_id in ("verify", "finalize", "finalize_fallback"):
        check(f"{node_id}: trace id of the search", nodes[node_id]["tool_parameters"]["trace_id"]["value"] == "{{#search.trace_id#}}")
    check("verify: the draft is the whole text of the compose node", param(nodes["verify"], "draft") == "{{#compose.text#}}")


def test_judge_node_is_optional():
    _payload, nodes, edges = graph(with_judge=False)
    check("judge off: no judge node, finalize right after verify", "judge" not in nodes and targets(edges, "verify", "source") == ["finalize"]
          and param(nodes["finalize"], "judge") == "")
    _payload, nodes, edges = graph(with_judge=True)
    check("judge on: verify -> judge -> finalize", targets(edges, "verify", "source") == ["judge"]
          and targets(edges, "judge", "source") == ["finalize"] and param(nodes["finalize"], "judge") == "{{#judge.text#}}")
    texts = json.dumps(nodes["judge"]["prompt_template"], ensure_ascii=False)
    compose = json.dumps(nodes["compose"]["prompt_template"], ensure_ascii=False)
    check("judge on: its own prompt, reading claims_for_judge only", texts != compose and "{{#verify.claims_for_judge#}}" in texts
          and "{{#search.evidence#}}" not in texts and "{{#sys.query#}}" not in texts)
    check("judge off by default in state.json", STATE.get("with_judge") is False)


def test_llm_settings():
    _payload, nodes, _edges = graph(with_judge=True)
    llms = [d for d in nodes.values() if d["type"] == "llm"]
    check("llm: three model nodes with the judge", len(llms) == 3)
    check("llm: temperature 0 and gemma-4-31b-it on OpenRouter", all(
        d["model"]["completion_params"]["temperature"] == 0 and d["model"]["name"] == "google/gemma-4-31b-it"
        and d["model"]["provider"] == "langgenius/openrouter/openrouter" for d in llms))
    check("llm: only the understanding node keeps the conversation", nodes["understand"].get("memory") and not nodes["compose"].get("memory"))


def test_failure_branches():
    _payload, nodes, edges = graph(with_judge=True)
    expected = {"understand": "error", "search": "error", "compose": "finalize_fallback", "verify": "finalize_fallback",
                "judge": "finalize_fallback", "finalize": "finalize_fallback", "finalize_fallback": "error"}
    got = {n: targets(edges, n, "fail-branch") for n in expected}
    check("failure: each model and tool node has its fail branch", all(got[n] == [t] for n, t in expected.items())
          and all(nodes[n].get("error_strategy") == "fail-branch" for n in expected), str(got))
    check("failure: the fallback finalize reads quotations only", param(nodes["finalize_fallback"], "judge") == builder.UNREADABLE_JUDGE)
    check("failure: the error answer guesses nothing", "lỗi" in nodes["error"]["answer"] and "{{#" not in nodes["error"]["answer"])


def test_hidden_optional_inputs():
    _payload, nodes, _edges = graph()
    fields = {v["variable"]: v for v in nodes["start"]["variables"]}
    check("start: ask_date and kb_revision only", set(fields) == {"ask_date", "kb_revision"})
    check("start: both hidden and optional", all(f.get("hide") is True and f["required"] is False for f in fields.values()))
    check("start: the revision defaults to live", fields["kb_revision"].get("default") == "live")


def test_refusal_is_built_by_code():
    payload, nodes, _edges = graph(with_judge=True)
    check("refuse: the answer is the tool's direct answer", nodes["refuse"]["answer"] == "{{#search.direct_answer#}}"
          and nodes["not_in_force"]["answer"] == "{{#search.direct_answer#}}" and nodes["ask"]["answer"] == "{{#search.ask_markdown#}}")
    words = ("chưa tìm thấy quy định", "không tìm thấy quy định", "ngoài phạm vi")
    check("refuse: no written refusal in the graph", not any(w in json.dumps(payload, ensure_ascii=False).casefold() for w in words))


def test_deploy_refuses_protected_targets():
    calls = []

    class Console:
        def call(self, *args, **kwargs):
            calls.append(args)
            return {}

    for state in ({**STATE, "app_id": REAL_APPS[0]}, {**STATE, "app_id": REAL_APPS[1]}, {**STATE, "dataset_id": REAL_KB}):
        try:
            deployer.deploy(Console(), state, write_state=False)
            check(f"deploy: refuses {state.get('app_id') or state['dataset_id']}", False)
        except SystemExit:
            check(f"deploy: refuses {state.get('app_id') if state.get('app_id') in REAL_APPS else state['dataset_id']}", True)
    check("deploy: no API call before refusing", calls == [], str(calls))


def test_prompt_hash_changes_with_prompts():
    check("prompts: state.json holds the hash of the prompts", STATE.get("prompt_hash") == builder.prompt_hash(HERE / "prompts"))
    with tempfile.TemporaryDirectory() as folder:
        copy = pathlib.Path(folder) / "prompts"
        shutil.copytree(HERE / "prompts", copy)
        before = builder.prompt_hash(copy)
        (copy / "compose.txt").write_text((copy / "compose.txt").read_text(encoding="utf-8") + "\n.", encoding="utf-8")
        check("prompts: editing a prompt changes the hash", builder.prompt_hash(copy) != before)


for test in (test_graph_shape, test_no_code_nodes, test_tools_point_to_test_kb, test_trace_id_is_chained, test_judge_node_is_optional,
             test_llm_settings, test_failure_branches, test_hidden_optional_inputs, test_refusal_is_built_by_code,
             test_deploy_refuses_protected_targets, test_prompt_hash_changes_with_prompts):
    run(test.__name__, test)

print(f"{len(FAILED)} check(s) failed" if FAILED else "all checks passed")
sys.exit(1 if FAILED else 0)
