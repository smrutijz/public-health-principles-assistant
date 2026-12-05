import json
import logging
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator

from app.services.harness import answer_question, answer_question_task, run_answer_pipeline

router = APIRouter(tags=["query"])
logger = logging.getLogger("query-api-v1")


class Feedback(BaseModel):
    rating: Literal["up", "down"]
    comment: str = ""


class QueryRequest(BaseModel):
    question: str | None = Field(None, min_length=3)
    thread_id: str | None = Field(None, description="Reuse for follow-ups in the same chat.")
    feedback: Feedback | None = Field(None, description="Optional thumbs + comment on the previous answer; "
                                                         "the agent decides whether to save a lesson to memory.")

    @model_validator(mode="after")
    def _need_one(self):
        if not self.question and not self.feedback:
            raise ValueError("Provide a question and/or feedback.")
        return self

    def fb(self) -> dict | None:
        return self.feedback.model_dump() if self.feedback else None


@router.post("/query-sync")
async def query_sync(req: QueryRequest):
    """Answer and wait for the final result (one JSON)."""
    try:
        return await run_in_threadpool(answer_question, req.question, req.thread_id, req.fb())
    except Exception as exc:
        logger.exception("Sync query failed")
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/query-stream")
async def query_stream(req: QueryRequest):
    """Same run, streamed as SSE: `started`, then `tool_call`/`tool_result` steps (searches, subagents, memory
    edits) as they happen, ending with `result` (the final answer JSON) or `error`."""
    def events():
        try:
            for ev in run_answer_pipeline(req.question, req.thread_id, req.fb()):
                yield f"data: {json.dumps(ev, default=str)}\n\n"
        except Exception as exc:
            logger.exception("Stream query failed")
            yield f"data: {json.dumps({'type': 'error', 'error': str(exc)})}\n\n"
    return StreamingResponse(events(), media_type="text/event-stream")


@router.post("/query", status_code=202)
async def query_async(req: QueryRequest):
    """Queue the question; poll GET /status/{task_id} for the final answer."""
    try:
        task = await run_in_threadpool(answer_question_task.apply_async,
                                       args=[req.question, req.thread_id, req.fb()])
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Task submission failed: {exc}")
    return {"success": True, "task_id": task.id,
            "message": f"Task submitted, check status via /api/v1/status/{task.id}"}
