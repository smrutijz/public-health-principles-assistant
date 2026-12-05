"""Ask the database a question and show the top matching chunks.
Run:  uv run python test/test_search.py "What are the main ways to fight disease germs?"
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.core.db import get_conn
from app.utils.llmHelper import build_embeddings

question = sys.argv[1] if len(sys.argv) > 1 else "What are the main ways to fight disease germs?"
vec = build_embeddings().embed_query(question)
vec_text = "[" + ",".join(map(str, vec)) + "]"

with get_conn() as conn, conn.cursor() as cur:
    cur.execute("select chunk_id, page_start, score, left(content, 150) "
                "from ph_hybrid_search(%s, %s::vector, 5)", (question, vec_text))
    for chunk_id, page, score, text in cur.fetchall():
        print(f"[{chunk_id}] page {page}  score {score:.4f}\n   {text}...\n")
