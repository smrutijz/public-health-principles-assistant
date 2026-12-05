import json
import logging
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator

from app.services.harness import answer_question, answer_question_task, run_answer_pipeline, thread_history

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

    regenerate: bool = Field(False, description="UI 'Regenerate': re-ask without counting it as implicit feedback.")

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
        return await run_in_threadpool(answer_question, req.question, req.thread_id, req.fb(), req.regenerate)
    except Exception as exc:
        logger.exception("Sync query failed")
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/query-stream")
async def query_stream(req: QueryRequest):
    """Same run, streamed as SSE: `started`, then `tool_call`/`tool_result` steps (searches, subagents, memory
    edits) as they happen, ending with `result` (the final answer JSON) or `error`."""
    def events():
        try:
            for ev in run_answer_pipeline(req.question, req.thread_id, req.fb(), req.regenerate):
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
                                       args=[req.question, req.thread_id, req.fb(), req.regenerate])
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Task submission failed: {exc}")
    return {"success": True, "task_id": task.id,
            "message": f"Task submitted, check status via /api/v1/status/{task.id}"}


@router.get("/thread/{thread_id}")
async def get_thread(thread_id: str):
    """Past turns of a chat (for resuming a session): [{question, answer, kind, supporting_chunks}]."""
    try:
        return {"thread_id": thread_id, "turns": await run_in_threadpool(thread_history, thread_id)}
    except Exception as exc:
        logger.exception("Thread history failed")
        raise HTTPException(status_code=500, detail=str(exc))
