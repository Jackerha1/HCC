"""Create the test app of the legal chatflow on the pilot, sync its draft, publish it and keep its service API key.

usage (from HCC-BE/parity, through the console login helper that puts DIFY_EMAIL and DIFY_PASSWORD in the environment):
    uv run python <helper> python3 -I ../../HCC/chatflow-legal/deploy-legal-chatflow.py

state.json names the test knowledge base, the app (empty: create it), the judge switch and the key file. The real
knowledge base and the two running apps are refused before any API call. The key file is written with mode 600 and
never printed.
"""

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
PROTECTED_APPS = {"860ac60f-c62d-4302-9a49-bd35b12b3371", "8acfa7d5-7e4d-41fd-bdcd-ead596204f7e"}
PROTECTED_DATASETS = {"c996d17c-dbf7-47ee-a316-49932bba2ca3"}


def load_builder():
    spec = importlib.util.spec_from_file_location("legal_builder", HERE / "build-legal-chatflow.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Console:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        csrf = next((c.value for c in self.jar if "csrf" in c.name), "")
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "X-CSRF-Token": csrf})
        try:
            with self.opener.open(req, timeout=120) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            raise SystemExit(f"{method} {path} -> HTTP {exc.code}: {exc.read().decode(errors='replace')[:300]}") from None
        return json.loads(raw) if raw else {}

    def login(self):
        password = base64.b64encode(os.environ["DIFY_PASSWORD"].encode()).decode()
        self.call("POST", "/console/api/login", {"email": os.environ["DIFY_EMAIL"], "password": password, "remember_me": True})


def guard(state: dict) -> None:
    if state.get("app_id") in PROTECTED_APPS or state.get("dataset_id") in PROTECTED_DATASETS:
        raise SystemExit("refused: the legal chatflow is deployed only to its own test app on the test knowledge base")


def deploy(console, state: dict, *, write_state: bool = True) -> str:
    guard(state)
    builder = load_builder()
    app_id = state.get("app_id") or ""
    if not app_id:
        app_id = console.call("POST", "/console/api/apps", {
            "name": state["app_name"], "mode": "advanced-chat", "icon_type": "emoji", "icon": "⚖️", "icon_background": "#E0F2FE",
            "description": "Chatflow kiểm chứng trên kho thử: tìm căn cứ, soạn ý, kiểm bằng code, chốt câu trả lời (gemma-4-31b-it)",
        })["id"]
        guard({**state, "app_id": app_id})
        print(f"created app {app_id}")
    try:
        draft_hash = console.call("GET", f"/console/api/apps/{app_id}/workflows/draft").get("hash")
    except SystemExit:
        draft_hash = None
    synced = console.call("POST", f"/console/api/apps/{app_id}/workflows/draft", builder.build(state, draft_hash))
    print(f"draft synced, hash {synced.get('hash')}")
    published = console.call("POST", f"/console/api/apps/{app_id}/workflows/publish", {"marked_name": "", "marked_comment": ""})
    print(f"published: {published.get('result', 'ok')}")
    key_file = (HERE / state["key_file"]).resolve()
    if not key_file.exists():
        keys = console.call("GET", f"/console/api/apps/{app_id}/api-keys").get("data", [])
        token = keys[0] if keys else console.call("POST", f"/console/api/apps/{app_id}/api-keys", {})
        key_file.parent.mkdir(parents=True, exist_ok=True)
        key_file.write_text(json.dumps({"app_id": app_id, "token": token["token"]}))
        os.chmod(key_file, 0o600)
        print(f"api key written to {key_file}")
    if write_state:
        state = {**state, "app_id": app_id, "prompt_hash": builder.prompt_hash()}
        (HERE / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return app_id


def main() -> int:
    state = json.loads((HERE / "state.json").read_text(encoding="utf-8"))
    guard(state)
    console = Console(state["base"])
    console.login()
    print(deploy(console, state))
    return 0


if __name__ == "__main__":
    sys.exit(main())
