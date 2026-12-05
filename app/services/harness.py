"""Question -> grounded answer, via a deepagents harness (memory + skills + checkpointer + Langfuse).

run_answer_pipeline(...)  generator of events ({"type":"tool_call"|"tool_result"|"result"}) -- feeds the SSE endpoint.
answer_question(...)      the assignment's function: drains the pipeline, returns the JSON-shaped dict.
answer_question_task      same, as a Celery task (async API: submit, poll /status, get the final answer).
Mirrors extraction-deepagent/app/services/harness.py: Postgres checkpointer if POSTGRES_DSN is set,
else in-memory; Langfuse handler built per run (fork-safe) and flushed in `finally`.
"""

from __future__ import annotations

import logging
import os
import uuid
from contextlib import nullcontext
from typing import Generator

from langfuse import get_client
from langfuse.langchain import CallbackHandler as LangfuseCallbackHandler
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver

from app.celery_app import celery_main
from app.utils.bookTools import ANSWER_RUBRIC, build_book_agent
from app.utils.groundingCheck import check_grounding
from app.utils.llmHelper import build_embeddings, build_llm
from app.utils.turnClassifier import classify_turn

logger = logging.getLogger("harness")


def _get_checkpointer_cm():
    """Postgres if POSTGRES_DSN is set (session pooler, port 5432), else in-memory."""
    dsn = os.environ.get("POSTGRES_DSN", "").strip()
    if dsn:
        return PostgresSaver.from_conn_string(dsn)
    logger.warning("POSTGRES_DSN not set -- checkpointing in memory only.")
    return nullcontext(InMemorySaver())


def build_user_message(question: str | None, feedback: dict | None) -> str:
    """Feedback (thumbs + comment) is just another human turn the agent reads -- see 'Memory policy' in AGENTS.md."""
    parts = []
    if feedback:
        parts.append(f"[USER FEEDBACK on your previous answer -- rating: {feedback.get('rating', 'n/a')}. "
                     f"{feedback.get('comment', '')}]")
    if question:
        parts.append(question)
    return "\n".join(parts)


REPEAT_THRESHOLD = 0.88     # cosine similarity between a new question and an earlier one in the same thread
_INTERNAL_PREFIXES = ("You have not submitted yet", "A grader reviewed your work", "[SIGNAL")


def _previous_questions(agent, config) -> list[str]:
    msgs = agent.get_state(config).values.get("messages", [])
    out = []
    for m in msgs:
        if m.__class__.__name__ == "HumanMessage" and isinstance(m.content, str) \
                and not m.content.startswith(_INTERNAL_PREFIXES) and not m.content.startswith("[USER FEEDBACK"):
            out.append(m.content)
    return out


def detect_repeat(prev: list[str], question: str | None) -> float | None:
    """Implicit-feedback signal: the user asks (nearly) the same question again in the same thread.
    Returns the max cosine similarity if it is >= REPEAT_THRESHOLD, else None."""
    if not question or not prev:
        return None
    vecs = build_embeddings().embed_documents([question] + prev)
    q, best = vecs[0], 0.0
    for v in vecs[1:]:
        dot = sum(a * b for a, b in zip(q, v))
        best = max(best, dot / ((sum(a * a for a in q) ** 0.5) * (sum(b * b for b in v) ** 0.5)))
    return round(best, 3) if best >= REPEAT_THRESHOLD else None


def _step_events(chunk: dict) -> Generator[dict, None, None]:
    """One `updates` chunk -> tool_call / tool_result events (main agent and subagents)."""
    data = chunk.get("data")
    if not isinstance(data, dict):
        return
    who = "subagent" if chunk.get("ns") else "main"
    for delta in data.values():
        msgs = delta.get("messages") if isinstance(delta, dict) else None
        if not isinstance(msgs, list):
            continue
        for m in msgs:
            for tc in getattr(m, "tool_calls", None) or []:
                yield {"type": "tool_call", "agent": who, "name": tc["name"], "args": tc["args"]}
            if m.__class__.__name__ == "ToolMessage":
                yield {"type": "tool_result", "agent": who, "name": m.name, "preview": str(m.content)[:160]}


def run_answer_pipeline(question: str | None, thread_id: str | None = None,
                        feedback: dict | None = None, regenerate: bool = False) -> Generator[dict, None, None]:
    thread_id = thread_id or f"chat_{uuid.uuid4().hex[:12]}"
    message = build_user_message(question, feedback)
    try:
        with _get_checkpointer_cm() as checkpointer:
            if isinstance(checkpointer, PostgresSaver):
                checkpointer.setup()
            llm = build_llm()
            agent, result_holder, question_ref, seen = build_book_agent(llm=llm, checkpointer=checkpointer)
            question_ref["question"] = question or "(feedback)"
            handler = LangfuseCallbackHandler()          # built here, after any fork
            config = {
                "configurable": {"thread_id": thread_id},
                "callbacks": [handler],
                "metadata": {"langfuse_session_id": thread_id, "langfuse_tags": ["public-health-qa"]},
            }
            question_ref.update(thread_id=thread_id, user_text=message)
            prev = _previous_questions(agent, config)
            # nothing to give feedback on in a fresh thread; a UI "Regenerate" click is not feedback
            question_ref["can_learn"] = (bool(prev) or bool(feedback)) and not regenerate
            if feedback and not question:
                turn = "feedback_only"
            elif prev and question:
                turn = classify_turn(llm, question, callbacks=[handler])
            else:
                turn = "question"
            question_ref["turn"] = turn
            if turn == "feedback_only":
                message = ("[SIGNAL: this message is ONLY feedback on your previous answer -- it asks nothing new. Do NOT "
                           "search the book. Call record_learning, then submit_answer(kind='feedback_ack') with a one-sentence "
                           "acknowledgement.]\n" + message)
            sim = None if regenerate else detect_repeat(prev, question)
            if sim is not None:
                message = (f"[SIGNAL: the user has asked this (or nearly the same) question earlier in this chat "
                           f"(similarity {sim}); the previous answer probably did not satisfy them -- record an implicit "
                           f"learning and answer again, better.]\n{message}")
            yield {"type": "started", "thread_id": thread_id, "repeat_signal": sim}
            for chunk in agent.stream({"messages": [("human", message)], "rubric": ANSWER_RUBRIC}, config=config,
                                      stream_mode="updates", subgraphs=True, version="v2"):
                yield from _step_events(chunk)

            for _ in range(2):   # the model occasionally ends without calling submit_answer -- nudge it
                if "result" in result_holder:
                    break
                agent.invoke({"messages": [("human", "You have not submitted yet. Call submit_answer now.")]},
                             config=config)
            result = result_holder.get("result")
            if result is None:
                raise RuntimeError("Agent finished without an accepted submit_answer call.")

            if result["kind"] == "answer":
                g = check_grounding(llm, result["answer"], result["evidence"], callbacks=[handler])
                result["model_confidence"] = result["confidence"]
                result["confidence"] = round(result["model_confidence"] * g["faithfulness"], 2)
                result.update(faithfulness=g["faithfulness"], sentences=g["sentences"],
                              unsupported_claims=g["unsupported_claims"])
            msgs = agent.get_state(config).values.get("messages", [])
            calls = [tc for m in msgs for tc in (getattr(m, "tool_calls", None) or [])]
            result["tools_used"] = [tc["name"] for tc in calls]
            result["learning_recorded"] = bool(result_holder.get("learning_recorded"))
            result["repeat_signal"] = sim
            result["thread_id"] = thread_id
            result["chunks_retrieved"] = len(seen)
            yield {"type": "result", "data": result}
    finally:
        get_client().flush()


def answer_question(question: str | None, thread_id: str | None = None, feedback: dict | None = None,
                    regenerate: bool = False) -> dict:
    """Answer one question (or process feedback). Same thread_id => follow-ups share conversation memory."""
    result = None
    for event in run_answer_pipeline(question, thread_id, feedback, regenerate):
        if event["type"] == "result":
            result = event["data"]
    return result


@celery_main.task
def answer_question_task(question: str | None = None, thread_id: str | None = None,
                         feedback: dict | None = None, regenerate: bool = False) -> dict:
    return answer_question(question, thread_id, feedback, regenerate)


def thread_history(thread_id: str) -> list[dict]:
    """Past turns of a chat, read from the checkpoint: [{question, answer, kind, supporting_chunks}] (oldest first)."""
    import json
    with _get_checkpointer_cm() as cp:
        agent = build_book_agent(llm=build_llm(), checkpointer=cp)[0]
        msgs = agent.get_state({"configurable": {"thread_id": thread_id}}).values.get("messages", [])
    pages: dict[str, int] = {}
    turns: list[dict] = []
    question, pending, n_q = None, None, 0
    for m in msgs:
        kind = m.__class__.__name__
        if kind == "HumanMessage" and isinstance(m.content, str) and not m.content.startswith(_INTERNAL_PREFIXES[:2]):
            lines = [ln for ln in m.content.splitlines() if not ln.startswith(("[SIGNAL", "[USER FEEDBACK"))]
            question = "\n".join(lines).strip() or "(feedback)"
            n_q += 1
        elif kind == "AIMessage":
            for tc in getattr(m, "tool_calls", None) or []:
                if tc["name"] == "submit_answer":
                    pending = tc["args"]
        elif kind == "ToolMessage" and m.name == "search_book":
            try:
                pages.update({r["chunk_id"]: r["page"] for r in json.loads(m.content)})
            except Exception:
                pass
        elif kind == "ToolMessage" and m.name == "submit_answer" and m.content == "ACCEPTED" and pending:
            ids = [] if pending.get("kind") == "feedback_ack" else list(dict.fromkeys(pending.get("chunk_ids", [])))
            if turns and turns[-1]["_q"] == n_q:      # the agent submitted twice for one question: keep the last
                turns.pop()
            turns.append({"_q": n_q, "question": question or "", "kind": pending.get("kind", "answer"),
                          "answer": pending["answer"] if ids or pending.get("kind") == "feedback_ack"
                          else "The book does not cover this question.",
                          "supporting_chunks": [{"chunk_id": c, "page": pages.get(c)} for c in ids]})
    return [{k: v for k, v in t.items() if k != "_q"} for t in turns]
