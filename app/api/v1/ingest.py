import logging
import os
import tempfile
import uuid

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from app.services.ingest import ingest_document_task, ingest_file, validate_pdf

router = APIRouter(tags=["ingest"])
logger = logging.getLogger("ingest-api-v1")

# Shared with the Celery worker (a docker volume in compose).
UPLOAD_DIR = os.getenv("UPLOAD_DIR", os.path.join(tempfile.gettempdir(), "ph_uploads"))


MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "").strip() or "100")


async def _save_upload(file: UploadFile, path: str) -> None:
    """Stream the upload to disk in 1 MB pieces (never the whole file in memory)."""
    size = 0
    with open(path, "wb") as out:
        while chunk := await file.read(1 << 20):
            size += len(chunk)
            if size > MAX_UPLOAD_MB * 1024 * 1024:
                out.close()
                os.remove(path)
                raise HTTPException(status_code=413, detail=f"File larger than {MAX_UPLOAD_MB} MB.")
            out.write(chunk)


def _check_pdf(file: UploadFile) -> None:
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")


@router.post("/ingest-sync", status_code=status.HTTP_200_OK)
async def ingest_sync(file: UploadFile = File(..., description="PDF to ingest")):
    """Ingest a PDF and wait for the result (can take minutes for a long book)."""
    _check_pdf(file)
    fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    try:
        await _save_upload(file, tmp_path)
        result = await run_in_threadpool(ingest_file, tmp_path, file.filename)
        return {"success": True, **result}
    except HTTPException:
        raise
    except ValueError as exc:   # InvalidDocumentError: bad/empty file
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:
        logger.exception("Sync ingest failed")
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


@router.post("/ingest", status_code=status.HTTP_202_ACCEPTED)
async def ingest_async(file: UploadFile = File(..., description="PDF to ingest")):
    """Queue a PDF for ingestion and return a task_id; poll GET /status/{task_id}."""
    _check_pdf(file)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    path = os.path.join(UPLOAD_DIR, f"{uuid.uuid4().hex}.pdf")
    await _save_upload(file, path)
    try:
        validate_pdf(path)   # fail fast (422) instead of queueing a doomed task
    except ValueError as exc:
        os.remove(path)
        raise HTTPException(status_code=422, detail=str(exc))
    try:
        task = await run_in_threadpool(ingest_document_task.apply_async, args=[path, file.filename])
    except Exception as exc:
        os.remove(path)
        logger.exception("Could not queue ingest task")
        raise HTTPException(status_code=500, detail=f"Task submission failed: {exc}")
    return {"success": True, "task_id": task.id,
            "message": f"Task submitted, check status via /api/v1/status/{task.id}"}
