"""Batching + OCR cache test on a 3-page PDF (= 2 batches: pages 1-2, page 3).
  1. ingest   -> OCRs 2 batches (costs 3 ADI pages), prints chunk pages
  2. delete   -> removes document + chunks (the OCR cache is kept)
  3. ingest   -> should be much faster: both batches come from the cache
Check the worker/api log for "cache hit":  docker compose logs api | grep "OCR pages"
Run:  uv run python test/test_cache.py
"""
import os
import sys
import time

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.core.db import get_conn

BASE = "http://localhost:8000/api/v1"
PDF = "data/sample3.pdf"
NAME = os.path.basename(PDF)   # filename used for upload, DB lookup and delete


def ingest() -> None:
    t = time.time()
    with open(PDF, "rb") as f:
        r = httpx.post(f"{BASE}/ingest-sync", timeout=600,
                       files={"file": (NAME, f)})
    print(f"  {r.status_code} {r.json()}  ({time.time() - t:.1f}s)")


def show_chunks() -> None:
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("select chunk_id, page_start, page_end, chapter from ph_chunks c "
                    "join ph_documents d on d.id = c.document_id where d.filename = %s order by c.id", (NAME,))
        for row in cur.fetchall():
            print("   ", row)


print("1) first ingest (real OCR):")
ingest()
show_chunks()

print("2) delete:")
print("  ", httpx.delete(f"{BASE}/documents-sync", params={"filename": NAME}).json())

print("3) second ingest (should hit the cache, no new ADI pages):")
ingest()
show_chunks()
