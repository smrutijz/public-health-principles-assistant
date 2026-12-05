"""
Ingestion pipeline: hash -> dedup -> OCR -> chunk -> embed -> store.

Dedup key is the SHA-256 of the file bytes (renaming doesn't fool it; an
edited file counts as new). A document is only skipped when a previous run
finished ('done'); failed/stale runs are retried from scratch.
"""

from __future__ import annotations

import hashlib
import logging
import os

from psycopg2.extras import execute_values
from pypdf import PdfReader

from app.celery_app import celery_main
from app.core.db import get_conn
from app.utils.adiExtractor import extract_pdf
from app.utils.chunking import chunk_paragraphs
from app.utils.llmHelper import build_embeddings

logger = logging.getLogger("ingest")

EMBED_BATCH = 64
STALE_AFTER = "15 minutes"   # a 'processing' row older than this is treated as dead


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _claim_document(cur, sha: str, filename: str) -> tuple[str | None, dict | None]:
    """Return (document_id, None) if we should ingest, or (None, result) if we should stop."""
    cur.execute(
        f"""select id, status, ingested_at > now() - interval '{STALE_AFTER}'
            from ph_documents where sha256 = %s for update""", (sha,))
    row = cur.fetchone()
    if row is None:
        cur.execute(
            "insert into ph_documents (filename, sha256) values (%s, %s) returning id",
            (filename, sha))
        return str(cur.fetchone()[0]), None
    doc_id, status, recent = str(row[0]), row[1], row[2]
    if status == "done":
        return None, {"status": "skipped", "reason": "already ingested", "document_id": doc_id}
    if status == "processing" and recent:
        return None, {"status": "in_progress", "document_id": doc_id}
    # failed or stale: wipe partial work and retry
    cur.execute("delete from ph_chunks where document_id = %s", (doc_id,))
    cur.execute("update ph_documents set status='processing', ingested_at=now(), filename=%s where id=%s",
                (filename, doc_id))
    return doc_id, None


def ingest_file(path: str, filename: str | None = None) -> dict:
    filename = filename or os.path.basename(path)
    sha = _sha256(path)

    with get_conn() as conn:
        with conn.cursor() as cur:
            doc_id, early = _claim_document(cur, sha, filename)
        conn.commit()   # release the row lock, make 'processing' visible
    if early:
        logger.info("ingest %s: %s", filename, early["status"])
        return early

    try:
        pages = len(PdfReader(path).pages)
        paragraphs = extract_pdf(path)
        chunks = chunk_paragraphs(paragraphs)
        if not chunks:
            raise RuntimeError("OCR produced no text chunks")

        embedder = build_embeddings()
        vectors: list[list[float]] = []
        for i in range(0, len(chunks), EMBED_BATCH):
            vectors += embedder.embed_documents([c.content for c in chunks[i:i + EMBED_BATCH]])

        rows = [
            (doc_id, c.chunk_id, c.content, c.page_start, c.page_end, c.chapter, c.section,
             "[" + ",".join(map(str, v)) + "]")
            for c, v in zip(chunks, vectors)
        ]
        with get_conn() as conn:
            with conn.cursor() as cur:
                execute_values(
                    cur,
                    """insert into ph_chunks
                       (document_id, chunk_id, content, page_start, page_end, chapter, section, embedding)
                       values %s""",
                    rows, template="(%s,%s,%s,%s,%s,%s,%s,%s::vector)")
                cur.execute("update ph_documents set status='done', pages=%s, ingested_at=now() where id=%s",
                            (pages, doc_id))
            conn.commit()
    except Exception:
        logger.exception("ingest %s failed", filename)
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("update ph_documents set status='failed' where id=%s", (doc_id,))
            conn.commit()
        raise

    logger.info("ingest %s: %d chunks, %d pages", filename, len(chunks), pages)
    return {"status": "ingested", "document_id": doc_id, "pages": pages, "chunks": len(chunks)}


@celery_main.task(bind=True, name="app.services.ingest.ingest_document_task")
def ingest_document_task(self, file_path: str, filename: str) -> dict:
    """Async wrapper: runs ingest_file in a Celery worker, then deletes the
    uploaded file (the API saved it to a volume shared with the worker)."""
    try:
        return ingest_file(file_path, filename)
    finally:
        if os.path.exists(file_path):
            os.remove(file_path)
