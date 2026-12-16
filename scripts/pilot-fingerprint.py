"""Fingerprint of what the work on the legal test knowledge base must never change on the pilot: the real knowledge base
and every app that already exists. It only runs SELECTs on hcc_pilot and counts objects in Weaviate; conversations and
messages of users are not part of it.

usage (from HCC/HCC):
    python3 -I scripts/pilot-fingerprint.py --out eval/gold-legal/baseline-fingerprint.json
    python3 -I scripts/pilot-fingerprint.py --compare eval/gold-legal/baseline-fingerprint.json

--compare exits 1 when a line differs from the baseline. Apps created after the baseline (the test app) are listed as
new and are not a difference. The Weaviate key is read from the Weaviate container's environment and never printed.
"""

import argparse
import hashlib
import json
import subprocess
import sys
import urllib.request

PG = "hcc-dev-postgres-1"
DATABASE = "hcc_pilot"
WEAVIATE = "hcc-dev-weaviate-1"
WEAVIATE_URL = "http://localhost:8089"
REAL_KB = "c996d17c-dbf7-47ee-a316-49932bba2ca3"


def rows(sql: str) -> list[list[str]]:
    out = subprocess.run(
        ["docker", "exec", PG, "psql", "-U", "postgres", "-d", DATABASE, "-At", "-F", "\t", "-v", "ON_ERROR_STOP=1", "-c", sql],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [line.split("\t") for line in out.splitlines() if line]


def digest(lines: list[list[str]]) -> str:
    return hashlib.sha256("\n".join("\t".join(line) for line in lines).encode()).hexdigest()


def weaviate_key() -> str:
    env = subprocess.run(
        ["docker", "inspect", WEAVIATE, "--format", "{{range .Config.Env}}{{println .}}{{end}}"], capture_output=True, text=True, check=True
    ).stdout
    for line in env.splitlines():
        if line.startswith("AUTHENTICATION_APIKEY_ALLOWED_KEYS="):
            return line.split("=", 1)[1].split(",")[0]
    return ""


def weaviate_count(class_name: str) -> int:
    query = "{ Aggregate { " + class_name + " { meta { count } } } }"
    request = urllib.request.Request(
        f"{WEAVIATE_URL}/v1/graphql",
        data=json.dumps({"query": query}).encode(),
        headers={"Authorization": f"Bearer {weaviate_key()}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        result = json.load(response)
    if result.get("errors"):
        raise RuntimeError(f"weaviate: {json.dumps(result['errors'])[:300]}")
    return int(result["data"]["Aggregate"][class_name][0]["meta"]["count"])


def class_name(dataset_id: str, index_struct: str) -> str:
    try:
        prefix = ((json.loads(index_struct) if index_struct else {}).get("vector_store") or {}).get("class_prefix")
    except ValueError:
        prefix = None
    return prefix or f"Vector_index_{dataset_id.replace('-', '_')}_Node"


def knowledge_base(dataset_id: str) -> dict:
    (dataset,) = rows(
        "select id, name, updated_at, coalesce(indexing_technique, ''), coalesce(embedding_model_provider, ''), "
        "coalesce(embedding_model, ''), md5(coalesce(retrieval_model::text, '')), coalesce(index_struct, ''), "
        f"coalesce(chunk_structure, '') from datasets where id = '{dataset_id}'"
    )
    documents = rows(
        "select id, updated_at, enabled, archived, indexing_status, md5(coalesce(doc_metadata::text, '')), doc_form "
        f"from documents where dataset_id = '{dataset_id}' order by id"
    )
    segments = rows(
        "select id, updated_at, enabled, status, coalesce(index_node_id, ''), md5(content), md5(coalesce(answer, '')) "
        f"from document_segments where dataset_id = '{dataset_id}' order by id"
    )
    children = rows(
        "select id, updated_at, coalesce(index_node_id, ''), md5(content) "
        f"from child_chunks where dataset_id = '{dataset_id}' order by id"
    )
    name = class_name(dataset_id, dataset[7])
    return {
        "dataset": digest([dataset]),
        "documents": len(documents),
        "documents_hash": digest(documents),
        "segments": len(segments),
        "segments_hash": digest(segments),
        "child_chunks": len(children),
        "child_chunks_hash": digest(children),
        "weaviate_class": name,
        "weaviate_objects": weaviate_count(name),
    }


def apps() -> dict:
    out = {}
    for app_id, name, updated_at, workflow_id, config_id in rows(
        "select id, name, updated_at, coalesce(workflow_id::text, ''), coalesce(app_model_config_id::text, '') from apps order by id"
    ):
        workflows = rows(
            "select id, version, md5(graph), md5(coalesce(features, '')), updated_at "
            f"from workflows where app_id = '{app_id}' and (version = 'draft' or id::text = '{workflow_id or '-'}') order by version"
        )
        config = rows(f"select md5(row(c.*)::text) from app_model_configs c where id::text = '{config_id or '-'}'")
        out[app_id] = {
            "name": name,
            "updated_at": updated_at,
            "published_workflow": workflow_id,
            "workflows": digest(workflows),
            "model_config": digest(config),
        }
    return out


def fingerprint() -> dict:
    return {"knowledge_base": {REAL_KB: knowledge_base(REAL_KB)}, "apps": apps()}


def compare(baseline: dict, now: dict) -> list[str]:
    differences = []
    for dataset_id, before in baseline["knowledge_base"].items():
        after = now["knowledge_base"].get(dataset_id, {})
        differences += [f"kb {dataset_id} {key}: {before[key]} -> {after.get(key)}" for key in before if after.get(key) != before[key]]
    for app_id, before in baseline["apps"].items():
        after = now["apps"].get(app_id)
        if after is None:
            differences.append(f"app {app_id} ({before['name']}) is gone")
            continue
        name = before["name"]
        differences += [f"app {app_id} ({name}) {key}: {before[key]} -> {after[key]}" for key in before if after[key] != before[key]]
    return differences


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out")
    group.add_argument("--compare")
    args = parser.parse_args()
    now = fingerprint()
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(now, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        kb = now["knowledge_base"][REAL_KB]
        print(f"wrote {args.out}: kb {kb['documents']} documents, {kb['segments']} segments, {kb['child_chunks']} child chunks, "
              f"{kb['weaviate_objects']} vectors; {len(now['apps'])} apps")
        return 0
    with open(args.compare, encoding="utf-8") as fh:
        baseline = json.load(fh)
    differences = compare(baseline, now)
    new_apps = sorted(set(now["apps"]) - set(baseline["apps"]))
    for app_id in new_apps:
        print(f"new app (not a difference): {app_id} ({now['apps'][app_id]['name']})")
    for line in differences:
        print(f"DIFFERENT {line}")
    print("fingerprint: same as the baseline" if not differences else f"fingerprint: {len(differences)} differences")
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(main())
