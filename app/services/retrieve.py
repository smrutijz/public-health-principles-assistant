"""Hybrid (vector + keyword, RRF) retrieval over ph_chunks."""

from app.core.db import get_conn
from app.utils.llmHelper import build_embeddings


def hybrid_search(query: str, k: int = 8) -> list[dict]:
    vec = build_embeddings().embed_query(query)
    vec_text = "[" + ",".join(map(str, vec)) + "]"
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "select chunk_id, page_start, chapter, section, content, score "
            "from ph_hybrid_search(%s, %s::vector, %s)", (query, vec_text, k))
        return [
            {"chunk_id": cid, "page": page, "chapter": chapter, "section": section,
             "text": text, "score": round(float(score), 4)}
            for cid, page, chapter, section, text, score in cur.fetchall()
        ]
