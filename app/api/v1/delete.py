import logging

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool

from app.services.delete import delete_document, delete_document_task

router = APIRouter(tags=["delete"])
logger = logging.getLogger("delete-api-v1")


@router.delete("/documents-sync", status_code=status.HTTP_200_OK)
async def delete_sync(filename: str = Query(..., description="Filename used at ingest, e.g. book.pdf")):
    """Delete a document and its chunks. Unknown filename -> status 'skipped'."""
    try:
        result = await run_in_threadpool(delete_document, filename)
        return {"success": True, **result}
    except Exception as exc:
        logger.exception("Sync delete failed")
        raise HTTPException(status_code=500, detail=str(exc))


@router.delete("/documents", status_code=status.HTTP_202_ACCEPTED)
async def delete_async(filename: str = Query(..., description="Filename used at ingest, e.g. book.pdf")):
    """Queue a delete and return a task_id; poll GET /status/{task_id}."""
    try:
        task = await run_in_threadpool(delete_document_task.apply_async, args=[filename])
    except Exception as exc:
        logger.exception("Could not queue delete task")
        raise HTTPException(status_code=500, detail=f"Task submission failed: {exc}")
    return {"success": True, "task_id": task.id,
            "message": f"Task submitted, check status via /api/v1/status/{task.id}"}
