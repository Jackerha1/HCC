"""Add built .txt documents to an existing knowledge base with the same chunking as its documents.

usage: DIFY_EMAIL=... DIFY_PASSWORD=... python3 -I add-kb-docs.py --dataset ID [--base URL]
           [--rename "New knowledge base name"] [--replace] FILE.txt="Document name" [FILE.txt="Document name" ...]

A document whose name is already in the knowledge base is skipped. With --replace, every document whose
number (the part of its name before " - ") matches a new file's is deleted first and the file is added again.

The process rule, embedding model and retrieval settings are copied from the knowledge base's first
document and its own settings, so the new documents are split and searched like the old ones.
Waits until indexing finishes and prints the segment count of every new document.
"""

import argparse
import importlib.util
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

DEPLOY = pathlib.Path(__file__).resolve().parents[1] / "chatflow-verified" / "deploy-verified-chatflow.py"


def console_class():
    spec = importlib.util.spec_from_file_location("deploy", DEPLOY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Console


def upload(c, path):
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{path.name}\"\r\n"
            f"Content-Type: text/plain\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(c.base + "/console/api/files/upload?source=datasets", data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                                          "X-CSRF-Token": c.csrf()})
    try:
        with c.opener.open(req, timeout=120) as resp:
            return json.loads(resp.read())["id"]
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"upload {path.name} -> HTTP {exc.code}: {exc.read().decode(errors='replace')[:300]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--base", default="http://localhost")
    ap.add_argument("--rename")
    ap.add_argument("--replace", action="store_true")
    ap.add_argument("files", nargs="+", help='FILE.txt="Document name"')
    args = ap.parse_args()

    c = console_class()(args.base)
    c.login()
    ds = c.call("GET", f"/console/api/datasets/{args.dataset}")
    docs = c.call("GET", f"/console/api/datasets/{args.dataset}/documents?page=1&limit=100")["data"]
    if not docs:
        raise SystemExit("the knowledge base has no document to copy the chunking from")
    rule = c.call("GET", f"/console/api/datasets/process-rule?document_id={docs[0]['id']}")
    existing = {d["name"] for d in docs}

    def number(name):
        return name.split(" - ")[0].strip()

    wanted = []
    for item in args.files:
        path, _, name = item.partition("=")
        if name in existing and not args.replace:
            print(f"skip {name} (already in the knowledge base)")
            continue
        wanted.append((pathlib.Path(path), name))
    if args.replace:
        numbers = {number(name) for _, name in wanted}
        old = [d for d in docs if number(d["name"]) in numbers]
        for d in old:
            print(f"delete {d['name']} ({d['id']})")
        if old:
            query = urllib.parse.urlencode([("document_id", d["id"]) for d in old])
            c.call("DELETE", f"/console/api/datasets/{args.dataset}/documents?{query}")
    if args.rename and ds.get("name") != args.rename:
        c.call("PATCH", f"/console/api/datasets/{args.dataset}", {"name": args.rename})
        print(f"knowledge base renamed to {args.rename}")
    if not wanted:
        return

    file_ids = [upload(c, path) for path, _ in wanted]
    out = c.call("POST", f"/console/api/datasets/{args.dataset}/documents", {
        "data_source": {"type": "upload_file", "info_list": {
            "data_source_type": "upload_file", "file_info_list": {"file_ids": file_ids}}},
        "indexing_technique": ds["indexing_technique"],
        "process_rule": {"mode": rule["mode"], "rules": rule["rules"]},
        "doc_form": docs[0]["doc_form"],
        "doc_language": docs[0].get("doc_language") or "Vietnamese",
        "retrieval_model": ds["retrieval_model_dict"],
        "embedding_model": ds["embedding_model"],
        "embedding_model_provider": ds["embedding_model_provider"],
    })
    created, batch = out["documents"], out["batch"]
    for doc, (_, name) in zip(created, wanted):
        c.call("POST", f"/console/api/datasets/{args.dataset}/documents/{doc['id']}/rename", {"name": name})
    print(f"uploaded {len(created)} documents, batch {batch}")

    deadline = time.time() + 1800
    while time.time() < deadline:
        status = c.call("GET", f"/console/api/datasets/{args.dataset}/batch/{batch}/indexing-status")["data"]
        if all(s["indexing_status"] in ("completed", "error", "paused") for s in status):
            break
        time.sleep(10)
    names = {doc["id"]: name for doc, (_, name) in zip(created, wanted)}
    for s in status:
        print(f"{s['indexing_status']:9} {s.get('completed_segments')}/{s.get('total_segments')} segments  "
              f"{names.get(s['id'], s['id'])}" + (f"  error: {s.get('error')}" if s.get("error") else ""))
    if any(s["indexing_status"] != "completed" for s in status):
        sys.exit(1)


if __name__ == "__main__":
    main()
