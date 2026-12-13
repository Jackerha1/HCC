"""Set document metadata on the knowledge base and deploy the verified chatflow to local Dify.

usage: DIFY_EMAIL=... DIFY_PASSWORD=... python3 -I deploy-verified-chatflow.py <step> [options]
  metadata --dataset ID             create the metadata fields and fill them for the documents in DOC_METADATA
                                    (document content and indexes are not touched)
  deploy   --dataset ID [--app ID]  create the app (or reuse --app), sync the draft, publish it
  api-key  --app ID --out FILE      write a service API key of the app to FILE ({"token": ...})
"""

import argparse
import base64
import http.cookiejar
import importlib.util
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
APP_NAME = "Trợ lý Hành chính công (kiểm chứng trích dẫn)"

# Values read from each document's own header (số hiệu, cơ quan, ngày hiệu lực).
DOC_METADATA = {
    "36/2024/QH15": {"loai_van_ban": "Luật", "co_quan_ban_hanh": "Quốc hội", "hieu_luc_tu": "01/01/2025",
                     "tinh_trang": "Còn hiệu lực; một số điều được sửa đổi bởi Luật 118/2025/QH15 từ 01/07/2026"},
    "118/2025/QH15": {"loai_van_ban": "Luật", "co_quan_ban_hanh": "Quốc hội", "hieu_luc_tu": "01/07/2026",
                      "tinh_trang": "Còn hiệu lực; Điều 7 sửa đổi Luật 36/2024/QH15"},
    "94/2026/NĐ-CP": {"loai_van_ban": "Nghị định", "co_quan_ban_hanh": "Chính phủ", "hieu_luc_tu": "01/07/2026",
                      "tinh_trang": "Còn hiệu lực; thay thế Nghị định 160/2024/NĐ-CP"},
    "12/2025/TT-BCA": {"loai_van_ban": "Thông tư", "co_quan_ban_hanh": "Bộ Công an", "hieu_luc_tu": "01/03/2025",
                       "tinh_trang": "Hết hiệu lực từ 01/07/2026 (thay bởi Thông tư 108/2026/TT-BCA), trừ khoản 1, 2, 3 "
                                     "Điều 4 còn hiệu lực đến hết 28/02/2027"},
    "108/2026/TT-BCA": {"loai_van_ban": "Thông tư", "co_quan_ban_hanh": "Bộ Công an", "hieu_luc_tu": "01/07/2026",
                        "tinh_trang": "Còn hiệu lực; thay thế Thông tư 12/2025/TT-BCA"},
    "154/2025/TT-BTC": {"loai_van_ban": "Thông tư", "co_quan_ban_hanh": "Bộ Tài chính", "hieu_luc_tu": "01/01/2026",
                        "tinh_trang": "Còn hiệu lực; thay thế Thông tư 37/2023/TT-BTC"},
    "14/2025/TT-BXD": {"loai_van_ban": "Thông tư", "co_quan_ban_hanh": "Bộ Xây dựng", "hieu_luc_tu": "01/09/2025",
                       "tinh_trang": "Còn hiệu lực; một số điều được sửa đổi bởi Thông tư 17/2026/TT-BXD"},
    "17/2026/TT-BXD": {"loai_van_ban": "Thông tư", "co_quan_ban_hanh": "Bộ Xây dựng", "hieu_luc_tu": "01/07/2026",
                       "tinh_trang": "Còn hiệu lực; sửa đổi Thông tư 14/2025/TT-BXD"},
    "107/2026/TT-BCA": {"loai_van_ban": "Thông tư (QCVN 15:2026/BCA)", "co_quan_ban_hanh": "Bộ Công an",
                        "hieu_luc_tu": "01/07/2026", "tinh_trang": "Còn hiệu lực"},
    "79/2024/TT-BCA": {"loai_van_ban": "Thông tư", "co_quan_ban_hanh": "Bộ Công an", "hieu_luc_tu": "01/01/2025",
                       "tinh_trang": "Còn hiệu lực; một số điều được sửa đổi bởi Thông tư 13/2025/TT-BCA, "
                                     "Thông tư 51/2025/TT-BCA và Thông tư 62/2026/TT-BCA"},
    "62/2026/TT-BCA": {"loai_van_ban": "Thông tư", "co_quan_ban_hanh": "Bộ Công an", "hieu_luc_tu": "18/05/2026",
                       "tinh_trang": "Còn hiệu lực; Điều 7 sửa đổi Thông tư 79/2024/TT-BCA"},
    "13/2025/TT-BCA": {"loai_van_ban": "Thông tư", "co_quan_ban_hanh": "Bộ Công an", "hieu_luc_tu": "01/03/2025",
                       "tinh_trang": "Còn hiệu lực; Điều 12 sửa đổi Thông tư 79/2024/TT-BCA"},
    "51/2025/TT-BCA": {"loai_van_ban": "Thông tư", "co_quan_ban_hanh": "Bộ Công an", "hieu_luc_tu": "01/07/2025",
                       "tinh_trang": "Còn hiệu lực; sửa đổi Thông tư 79/2024/TT-BCA"},
    "155/2025/TT-BTC": {"loai_van_ban": "Thông tư", "co_quan_ban_hanh": "Bộ Tài chính", "hieu_luc_tu": "01/01/2026",
                        "tinh_trang": "Còn hiệu lực; thay thế Thông tư 60/2023/TT-BTC"},
}
FIELDS = ["so_hieu", "loai_van_ban", "co_quan_ban_hanh", "hieu_luc_tu", "tinh_trang"]


class Console:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def csrf(self):
        return next((c.value for c in self.jar if "csrf" in c.name), "")

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={
            "Content-Type": "application/json", "X-CSRF-Token": self.csrf()})
        try:
            with self.opener.open(req, timeout=120) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            raise SystemExit(f"{method} {path} -> HTTP {exc.code}: {exc.read().decode(errors='replace')[:500]}")
        return json.loads(raw) if raw else {}

    def login(self):
        email, password = os.environ["DIFY_EMAIL"], os.environ["DIFY_PASSWORD"]
        self.call("POST", "/console/api/login", {
            "email": email, "password": base64.b64encode(password.encode()).decode(), "remember_me": True})


def set_metadata(c, dataset_id):
    existing = {m["name"]: m["id"] for m in c.call("GET", f"/console/api/datasets/{dataset_id}/metadata")
                .get("doc_metadata", [])}
    for name in FIELDS:
        if name not in existing:
            existing[name] = c.call("POST", f"/console/api/datasets/{dataset_id}/metadata",
                                    {"type": "string", "name": name})["id"]
    docs = c.call("GET", f"/console/api/datasets/{dataset_id}/documents?page=1&limit=100")["data"]
    ops = []
    for d in docs:
        number = next((k for k in DOC_METADATA if d["name"].split(" - ")[0].endswith(k)), None)
        if not number:
            print(f"skip (no metadata defined): {d['name']}")
            continue
        values = {"so_hieu": number, **DOC_METADATA[number]}
        ops.append({"document_id": d["id"], "partial_update": False,
                    "metadata_list": [{"id": existing[k], "name": k, "value": values[k]} for k in FIELDS]})
    c.call("POST", f"/console/api/datasets/{dataset_id}/documents/metadata", {"operation_data": ops})
    print(f"metadata set on {len(ops)} documents")


def load_builder():
    spec = importlib.util.spec_from_file_location("builder", HERE / "build-verified-chatflow.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def deploy(c, dataset_id, app_id=None, *, name=APP_NAME, icon="⚖️",
           description="Trích nguyên văn → kiểm chứng bằng code → trả lời → kiểm số liệu (gemma-4-31b-it)", build=None):
    """Create the chat app (or reuse app_id), sync the draft that `build(dataset_id, hash)` returns, publish it."""
    if not app_id:
        app_id = c.call("POST", "/console/api/apps", {
            "name": name, "mode": "advanced-chat", "icon_type": "emoji", "icon": icon,
            "icon_background": "#E0F2FE", "description": description})["id"]
        print(f"created app {app_id}")
    try:
        draft_hash = c.call("GET", f"/console/api/apps/{app_id}/workflows/draft").get("hash")
    except SystemExit:
        draft_hash = None
    payload = (build or load_builder().build)(dataset_id, draft_hash)
    out = c.call("POST", f"/console/api/apps/{app_id}/workflows/draft", payload)
    print(f"draft synced, hash {out.get('hash')}")
    pub = c.call("POST", f"/console/api/apps/{app_id}/workflows/publish", {"marked_name": "", "marked_comment": ""})
    print(f"published: {pub.get('result', pub)}")
    return app_id


def api_key(c, app_id, out):
    keys = c.call("GET", f"/console/api/apps/{app_id}/api-keys").get("data", [])
    token = keys[0] if keys else c.call("POST", f"/console/api/apps/{app_id}/api-keys", {})
    pathlib.Path(out).write_text(json.dumps({"token": token["token"]}))
    os.chmod(out, 0o600)
    print(f"api key written to {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["metadata", "deploy", "api-key"])
    ap.add_argument("--dataset")
    ap.add_argument("--app")
    ap.add_argument("--out")
    ap.add_argument("--base", default="http://localhost")
    args = ap.parse_args()
    c = Console(args.base)
    c.login()
    if args.step == "metadata":
        set_metadata(c, args.dataset)
    elif args.step == "deploy":
        print(deploy(c, args.dataset, args.app))
    else:
        api_key(c, args.app, args.out)


if __name__ == "__main__":
    sys.exit(main())
