import logging

from fastapi import APIRouter, HTTPException

from app.celery_app import celery_main
from app.core.cancel import request_cancel

router = APIRouter(tags=["async-job"])
logger = logging.getLogger("task-status-api-v1")


@router.get("/status/{task_id}")
async def get_task_status(task_id: str):
    """State of an async job: pending / started / success / failure / cancelled."""
    result = celery_main.AsyncResult(task_id)
    state = result.state
    if state == "PENDING":
        # Celery reports unknown IDs as PENDING too; check the backend for a record.
        backend = celery_main.backend
        if not backend.get(backend.get_key_for_task(task_id)):
            raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
        return {"status": "pending"}
    if state == "SUCCESS":
        if isinstance(result.result, dict) and result.result.get("status") == "cancelled":
            return {"status": "cancelled"}
        return {"status": "success", "result": result.result}
    if state == "FAILURE":
        return {"status": "failure", "error": str(result.info)}
    if state == "REVOKED":
        return {"status": "cancelled"}
    return {"status": state.lower()}


@router.post("/cancel/{task_id}")
async def cancel_task(task_id: str):
    # Cooperative: the worker notices the flag between OCR batches and stops cleanly.
    request_cancel(task_id)
    return {"success": True, "message": f"Cancellation requested for task {task_id}."}
