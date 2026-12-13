def main(result: list, question: str) -> dict:
    """Find what later documents amend in the retrieved chunks (articles of an amended document, and lines of
    an amending document amended again) and build the query for a second search limited to amending documents."""
    hits = []
    for item in result or []:
        name = (item.get("metadata") or {}).get("document_name") or ""
        current, again = chunk_amendments(so_hieu(name), item.get("content") or "")
        hits += current + [later for _, later in again]
    hits = [AMENDMENTS[i] for i in sorted({AMENDMENTS.index(a) for a in hits})]
    titles = "; ".join(amendment_query(a) for a in hits)
    query = f"{question} ({titles})" if titles else question
    return {"amend_query": query[:1000], "need_amend": 1 if hits else 0}
