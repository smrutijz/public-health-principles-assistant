"""Agent tools + builder for the book Q&A deep agent.

search_book   -> hybrid retrieval; remembers every chunk it returned (`seen`).
submit_answer -> the ONLY way to finish; rejects chunk_ids that were never retrieved
                 (grounding check) and builds the assignment's JSON shape.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from deepagents import FilesystemPermission, RubricMiddleware, SubAgent, create_deep_agent
from deepagents.backends import CompositeBackend, FilesystemBackend, StateBackend
from langchain_core.tools import tool

from app.services.retrieve import hybrid_search
from app.utils.blobBackend import MemoryBackend, get_store

AGENT_FILES = Path(__file__).resolve().parent.parent / "agent_files"

ANSWER_RUBRIC = (
    "1) submit_answer was called and accepted. "
    "2) Every claim in the answer is supported by the cited chunks (no outside knowledge). "
    "3) The answer addresses every part of the question. "
    "4) It is concise (about 2-5 sentences). "
    "5) Confidence and uncertainty are honest about weak evidence."
)


def build_search_book_tool(seen: dict[str, dict]):
    @tool
    def search_book(query: str, k: int = 8) -> str:
        """Search the book (hybrid semantic + keyword). Returns the top-k chunks as JSON:
        chunk_id, page, chapter, text. Call again with different wording if results are off-topic."""
        rows = hybrid_search(query, max(1, min(k, 12)))
        for r in rows:
            seen[r["chunk_id"]] = r
        return json.dumps(
            [{"chunk_id": r["chunk_id"], "page": r["page"], "chapter": r["chapter"], "text": r["text"]} for r in rows],
            ensure_ascii=False)
    return search_book


def build_submit_answer_tool(seen: dict[str, dict], result_holder: dict, question_ref: dict):
    @tool
    def submit_answer(answer: str, chunk_ids: list[str], confidence: float, uncertainty: str = "",
                      kind: str = "answer") -> str:
        """Submit the final reply. kind='answer' (default): a book answer; chunk_ids = ids returned by search_book
        that support it; confidence 0-1; uncertainty = ONE plain, user-facing sentence about gaps/weak evidence in the
        book ('' if none) -- never mention revisions, graders, earlier responses or tools.
        kind='feedback_ack': ONLY when the user's message was pure feedback/preference (no new question): `answer` is a
        short acknowledgement; chunk_ids=[] and confidence=1."""
        turn = question_ref.get("turn")
        if kind == "answer" and turn == "feedback_only":
            return "REJECTED: the user message is only feedback. Use kind='feedback_ack' (acknowledge in one sentence)."
        if kind == "feedback_ack" and turn in ("question", "both"):
            return "REJECTED: the message contains a question. Answer it with kind='answer'."
        if kind == "feedback_ack":
            result_holder["result"] = {
                "question": question_ref["question"], "kind": "feedback_ack", "answer": answer.strip(),
                "supporting_chunks": [], "confidence": None, "uncertainty": "", "evidence": [],
            }
            return "ACCEPTED"
        unknown = [c for c in chunk_ids if c not in seen]
        if unknown:
            return f"REJECTED: chunk_ids never returned by search_book: {unknown}. Fix and resubmit."
        if not answer.strip():
            return "REJECTED: empty answer."
        if not chunk_ids and confidence > 0.2:
            return "REJECTED: no supporting chunks, so confidence must be <= 0.2 (say the book does not cover it)."
        if chunk_ids and confidence <= 0.2:
            return "REJECTED: low confidence means the book does not cover it -- resubmit with EMPTY chunk_ids."
        answer = answer.strip() if chunk_ids else "The book does not cover this question."   # never answer unsupported
        result_holder["result"] = {
            "question": question_ref["question"],
            "kind": "answer",
            "answer": answer,
            "supporting_chunks": [{"chunk_id": c, "page": seen[c]["page"]} for c in dict.fromkeys(chunk_ids)],
            "confidence": round(max(0.0, min(1.0, confidence)), 2),
            "uncertainty": uncertainty.strip() if chunk_ids else "No relevant passage found in the book.",
            "evidence": [{"chunk_id": c, "page": seen[c]["page"], "chapter": seen[c]["chapter"],
                          "text": seen[c]["text"]} for c in dict.fromkeys(chunk_ids)],
        }
        return "ACCEPTED"
    return submit_answer


LEARNED_KEY = "learned/learned_notes.md"      # NOT under /memories/: the agent has no filesystem path to it


def build_record_learning_tool(store, result_holder: dict, question_ref: dict):
    @tool
    def record_learning(note: str, trigger: str) -> str:
        """Append ONE short, general lesson to the human-review inbox (write-only: you can never read it back, and it
        does not change your behaviour until a human merges it into AGENTS.md). Use ONLY on a feedback signal from the
        USER. trigger = 'explicit' (user said so: correction, preference, thumbs, 'remember') or 'implicit' (user repeated
        or rephrased an earlier question, or asked for clarification -- the earlier answer probably fell short).
        note = the lesson in one sentence (max 300 chars), no personal data, no unverified claims about the book."""
        if result_holder.get("learning_recorded"):
            return "ALREADY RECORDED for this turn."
        if not question_ref.get("can_learn"):
            return "REJECTED: this is the first message of the chat, so there is no earlier answer to give feedback on."
        if trigger not in ("explicit", "implicit"):
            return "REJECTED: trigger must be 'explicit' or 'implicit'."
        note = " ".join(note.split())[:300]
        if not note:
            return "REJECTED: empty note."
        cur = store.get(LEARNED_KEY)
        text = cur.decode("utf-8") if cur else "# Learned notes (pending human review)\n"
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        text += (f"\n- [{stamp}] ({trigger}) thread={question_ref.get('thread_id')} "
                 f"user said: {question_ref.get('user_text', '')[:200]!r}\n  lesson: {note}\n")
        store.put(LEARNED_KEY, text.encode("utf-8"))
        result_holder["learning_recorded"] = True
        return "RECORDED for human review."
    return record_learning


def build_book_agent(*, llm: Any, checkpointer: Any) -> tuple[Any, dict, dict, dict]:
    """Returns (agent, result_holder, question_ref, seen). All three dicts are per-run closure state."""
    seen: dict[str, dict] = {}
    result_holder: dict = {}
    question_ref: dict = {}
    search_book = build_search_book_tool(seen)
    submit_answer = build_submit_answer_tool(seen, result_holder, question_ref)

    # /memories/ -> Blob, READ-ONLY rules (AGENTS.md: created from the bundled seed ONLY if missing -- first deployment;
    #   after that the Blob copy is the live one and only a human changes it, see scripts/memory_sync.py).
    # learned/learned_notes.md -> Blob, WRITE-ONLY for the agent via record_learning (never readable, never loaded).
    # /skills/   -> bundled files on disk, read-only, loaded once by the skills middleware.
    store = get_store()
    memory = MemoryBackend(store, prefix="memories")
    memory.seed("/AGENTS.md", (AGENT_FILES / "memory_seed" / "AGENTS.md").read_text(encoding="utf-8"))   # ONCE: first deployment only
    record_learning = build_record_learning_tool(store, result_holder, question_ref)
    backend = CompositeBackend(
        default=StateBackend(),
        routes={
            "/memories/": memory,
            "/skills/": FilesystemBackend(root_dir=AGENT_FILES / "skills", virtual_mode=True),
        },
    )
    read_only = [FilesystemPermission(operations=["write"], paths=["/skills/**", "/memories/**"], mode="deny")]
    no_memory_write = [FilesystemPermission(operations=["write"], paths=["/memories/**", "/skills/**"], mode="deny")]

    researcher = SubAgent(
        name="evidence-researcher",
        description=("Given ONE sub-question about the book, runs 1-3 searches and returns the relevant chunk_ids "
                     "with a one-line quote each. Use for multi-part questions."),
        system_prompt=("You find evidence in the book for one sub-question. Use search_book (rephrase if needed). "
                       "Reply ONLY with a list: chunk_id | page | short quote. No outside knowledge."),
        tools=[search_book],
        skills=["/skills/"],
        permissions=no_memory_write,
    )

    agent = create_deep_agent(
        model=llm,
        system_prompt=("You answer questions about the book 'Principles of Public Health' using search_book. "
                       "Follow the book-qa skill; for multi-part/synthesis questions also follow multi-part-reasoning. "
                       "Always finish with submit_answer. "
                       "Your rules are in /memories/AGENTS.md (read-only). Follow its 'Memory policy': on a feedback signal from the USER "
                       "(explicit, or implicit such as a repeated/rephrased question or a clarification request) call record_learning; "
                       "never otherwise. `uncertainty` in submit_answer is shown to the user: "
                       "one plain sentence about the book's evidence; never mention revisions, graders, prior responses or tools."),
        tools=[search_book, submit_answer, record_learning],
        subagents=[researcher],
        middleware=[RubricMiddleware(model=llm, max_iterations=2)],
        backend=backend,
        memory=["/memories/AGENTS.md"],
        skills=["/skills/"],
        permissions=read_only,
        checkpointer=checkpointer,
    )
    return agent, result_holder, question_ref, seen
