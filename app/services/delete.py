"""Delete an ingested document by filename. Chunks go with it (FK cascade)."""

from __future__ import annotations

import logging

from app.celery_app import celery_main
from app.core.db import get_conn

logger = logging.getLogger("delete")


def delete_document(filename: str) -> dict:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("select id, status from ph_documents where filename = %s for update", (filename,))
            docs = cur.fetchall()
            if not docs:
                return {"status": "skipped", "reason": "file not found", "filename": filename}
            if any(status == "processing" for _, status in docs):
                return {"status": "in_progress", "reason": "ingestion still running", "filename": filename}

            ids = [str(d[0]) for d in docs]
            cur.execute("select count(*) from ph_chunks where document_id = any(%s::uuid[])", (ids,))
            n_chunks = cur.fetchone()[0]
            cur.execute("delete from ph_documents where id = any(%s::uuid[])", (ids,))  # cascades to chunks
        conn.commit()
    logger.info("deleted %s: %d document(s), %d chunk(s)", filename, len(ids), n_chunks)
    return {"status": "deleted", "filename": filename, "documents": len(ids), "chunks": n_chunks}


@celery_main.task(bind=True, name="app.services.delete.delete_document_task")
def delete_document_task(self, filename: str) -> dict:
    return delete_document(filename)
