import logging
import os
import tempfile
import uuid

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from app.services.ingest import ingest_document_task, ingest_file

router = APIRouter(tags=["ingest"])
logger = logging.getLogger("ingest-api-v1")

# Shared with the Celery worker (a docker volume in compose).
UPLOAD_DIR = os.getenv("UPLOAD_DIR", os.path.join(tempfile.gettempdir(), "ph_uploads"))


def _check_pdf(file: UploadFile) -> None:
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")


@router.post("/ingest-sync", status_code=status.HTTP_200_OK)
async def ingest_sync(file: UploadFile = File(..., description="PDF to ingest")):
    """Ingest a PDF and wait for the result (can take minutes for a long book)."""
    _check_pdf(file)
    tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    try:
        tmp.write(await file.read())
        tmp.close()
        result = await run_in_threadpool(ingest_file, tmp.name, file.filename)
        return {"success": True, **result}
    except Exception as exc:
        logger.exception("Sync ingest failed")
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        tmp.close()
        os.unlink(tmp.name)


@router.post("/ingest", status_code=status.HTTP_202_ACCEPTED)
async def ingest_async(file: UploadFile = File(..., description="PDF to ingest")):
    """Queue a PDF for ingestion and return a task_id; poll GET /status/{task_id}."""
    _check_pdf(file)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    path = os.path.join(UPLOAD_DIR, f"{uuid.uuid4().hex}.pdf")
    with open(path, "wb") as f:
        f.write(await file.read())
    try:
        task = await run_in_threadpool(ingest_document_task.apply_async, args=[path, file.filename])
    except Exception as exc:
        os.remove(path)
        logger.exception("Could not queue ingest task")
        raise HTTPException(status_code=500, detail=f"Task submission failed: {exc}")
    return {"success": True, "task_id": task.id,
            "message": f"Task submitted, check status via /api/v1/status/{task.id}"}
