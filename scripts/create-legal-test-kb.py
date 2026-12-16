"""Create (or find) the pilot's test knowledge base for the legal acts, with the embedding and retrieval settings of the
real knowledge base, and write its id to chatflow-legal/state.json.

    uv run python scripts/create-legal-test-kb.py

The real knowledge base is only read (its settings); the script refuses to treat the real knowledge base or the two
real apps as the test one, whatever the backend's switches say. It runs HCC-BE's Django shell with the pilot's
environment (pilot-stack.sh manage), so the dataset is created the way the console creates one.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
STATE = HERE / "chatflow-legal" / "state.json"
REAL_KB = "c996d17c-dbf7-47ee-a316-49932bba2ca3"
REAL_APPS = ("8acfa7d5-7e4d-41fd-bdcd-ead596204f7e", "860ac60f-c62d-4302-9a49-bd35b12b3371")
NAME = "Kho thử - Pháp luật giao thông (cây điều khoản)"
DESCRIPTION = "Kho thử của workflow nạp văn bản pháp luật: Nghị định 168/2024, Nghị định 238/2026, Thông tư 108/2026."

CODE = r"""
import json, os
from apps.datasets.models import Dataset
from apps.datasets import services
real = Dataset.objects.get(id=os.environ["LEGAL_REAL_KB"])
found = Dataset.objects.filter(tenant_id=real.tenant_id, name=os.environ["LEGAL_TEST_KB_NAME"]).first()
created = found is None
if created:
    found = services.create_dataset(
        real.tenant_id, real.created_by, os.environ["LEGAL_TEST_KB_NAME"],
        description=os.environ["LEGAL_TEST_KB_DESCRIPTION"], indexing_technique=real.indexing_technique,
        permission=real.permission, embedding_model=real.embedding_model,
        embedding_provider=real.embedding_model_provider, retrieval_model=real.retrieval_model,
    )
print("LEGAL_KB_RESULT " + json.dumps({
    "dataset_id": str(found.id), "created": created, "tenant_id": str(found.tenant_id), "name": found.name,
    "embedding": [found.embedding_model_provider, found.embedding_model], "retrieval_model": found.retrieval_model,
    "same_as_real": [found.embedding_model_provider, found.embedding_model, found.retrieval_model]
                    == [real.embedding_model_provider, real.embedding_model, real.retrieval_model],
}, ensure_ascii=False))
"""


def main() -> int:
    env = {**os.environ, "LEGAL_REAL_KB": REAL_KB, "LEGAL_TEST_KB_NAME": NAME, "LEGAL_TEST_KB_DESCRIPTION": DESCRIPTION}
    done = subprocess.run(
        [str(HERE / "pilot-stack" / "pilot-stack.sh"), "manage", "shell", "-c", CODE], env=env, capture_output=True, text=True
    )
    lines = [line for line in done.stdout.splitlines() if line.startswith("LEGAL_KB_RESULT ")]
    if done.returncode != 0 or not lines:
        print(done.stderr[-2000:], file=sys.stderr)
        return 1
    result = json.loads(lines[-1].removeprefix("LEGAL_KB_RESULT "))
    if result["dataset_id"] == REAL_KB or result["dataset_id"] in REAL_APPS:
        print("refused: the test knowledge base would be a real one", file=sys.stderr)
        return 1
    if not result["same_as_real"]:
        print("the test knowledge base's embedding or retrieval settings differ from the real one's", file=sys.stderr)
        return 1
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    state.update({"dataset_id": result["dataset_id"], "dataset_name": result["name"], "tenant_id": result["tenant_id"]})
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("dataset_id", "created", "name", "embedding")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
