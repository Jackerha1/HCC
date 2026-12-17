"""Vectors of the search queries of a CLI run, from the knowledge base's embedding model run on this machine, for the
semantic leg of legal-cli-eval.py (no model provider call).

    python -I legal-embed-queries.py <model folder> <run folder>     (a Python with sentence-transformers installed)

Reads the queries of <run>/pools.json (written by the pool stage) and writes <run>/query-vectors.json ({query: vector},
normalised as the app stores them); queries already in the file are kept. The model folder holds BAAI/bge-m3, the model
the test knowledge base was indexed with: before trusting the vectors, compare a few chunk texts embedded here with the
vectors Weaviate holds for them (cosine 1.0 when the model is the same).
"""

import json
import sys
from pathlib import Path

from sentence_transformers import SentenceTransformer


def main() -> None:
    model_dir, run = Path(sys.argv[1]), Path(sys.argv[2])
    pools = json.loads((run / "pools.json").read_text(encoding="utf-8"))
    out_path = run / "query-vectors.json"
    vectors = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {}
    queries = sorted({q for item in pools.values() for q in item["queries"]} - set(vectors))
    if queries:
        model = SentenceTransformer(str(model_dir), device="cpu")
        for query, vector in zip(queries, model.encode(queries, normalize_embeddings=True, batch_size=16), strict=True):
            vectors[query] = [float(x) for x in vector]
    out_path.write_text(json.dumps(vectors, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(queries)} câu truy vấn mới, {len(vectors)} vector trong {out_path}")


if __name__ == "__main__":
    main()
