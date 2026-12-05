# Public Health Principles Assistant

RAG chatbot over the scanned 123-page book *Principles of Public Health* (Project Gutenberg).
OCR -> chunking -> embeddings in Postgres/pgvector -> a LangChain `deepagents` agent that answers only from retrieved
chunks and cites them. Answer shape: `{"question","answer","supporting_chunks":[{"chunk_id","page"}]}` (+ confidence extras).

Answer function: `app.services.harness.answer_question(question, thread_id=None) -> dict`.
Sample output for the three assignment questions: `outputs/answers.json`.

## Run
```
uv sync
cp .env.example .env            # fill in keys
uv run python scripts/apply_schema.py
docker compose up -d --build    # redis + api (:8000) + celery worker
uv run python scripts/ingest_async.py              # ingest the book (cached OCR makes re-runs free)
uv run python test/test_query.py sync              # or: async
uv run python test/test_features.py                # multi-turn, memory write, Langfuse, off-topic
```
API (each has sync + async/Celery): `POST /api/v1/ingest-sync|ingest`, `POST /api/v1/query-sync|query`,
`POST /api/v1/query-stream` (SSE: live `tool_call`/`tool_result` steps, then the final `result`),
`DELETE /api/v1/documents-sync|documents`, `GET /api/v1/status/{id}`, `POST /api/v1/cancel/{id}`.

## Deploy (Azure App Service, Linux custom container + Redis sidecar)
- **Image:** `.github/workflows/docker-publish.yml` builds the Dockerfile on every push to `main` and pushes
  `smrutijz/public-health-principles-assistant:latest` (and `:<short-sha>`) to Docker Hub. One-time setup: add the repo
  secret `DOCKERHUB_TOKEN` (Docker Hub access token, Read & Write). One image runs the API and the Celery worker together (`start.sh`).
- **Main container:** that image, app setting `WEBSITES_PORT=8000` (App Service only routes external traffic to the main
  container). Add all `.env` values as app settings, plus `REDIS_BROKER=redis://localhost:6379/0` and
  `REDIS_BACKEND=redis://localhost:6379/1`.
- **One app container + one Redis sidecar.** The production `Dockerfile` runs `start.sh`: the Celery worker (background)
  and uvicorn (foreground) in the SAME container, so leave the main container's startup command EMPTY. The only sidecar is
  `redis:7` on port 6379 (shares `localhost`). If either process dies, the container exits and App Service restarts it.
  Because API and worker share one filesystem, async ingest uploads work too.
- **Local dev:** `docker-compose.yml` builds `Dockerfile.dev` (API only, same code as the old Dockerfile) and runs the
  worker and Redis as separate compose services. Production image = `Dockerfile`; dev image = `Dockerfile.dev`.
- **Caveats:** (1) sidecar/custom-container support on the *Free (F1)* tier is unconfirmed - Microsoft's docs name no tier;
  if portal creation refuses it, Basic (B1) is the usual minimum. (2) Redis in a sidecar is ephemeral: task results vanish
  on restart. (3) Uploads/OCR cache in the container are lost on restart (OCR cache is in Blob when `AZURE_STORAGE_*` is set).

## Chat UI (`ui/`, `Dockerfile.ui`)
Static page + nginx that proxies `/api/` to the API (same origin, no CORS). Built by `.github/workflows/docker-publish-ui.yml`
to `smrutijz/public-health-principles-assistant-ui`. Deploy as its own Azure Web App with app settings `API_BASE=<api url>`
(required; a trailing slash is tolerated) and `WEBSITES_PORT=80`. Features: stream on/off toggle, one session id per page load
(refresh = new thread; paste an old id to resume - history is reloaded from `GET /api/v1/thread/{id}`), Regenerate
(`regenerate: true`, not counted as implicit feedback), Edit, thumbs feedback, confidence, page citations, amber highlight on unsupported sentences.
Local: `docker build -f Dockerfile.ui -t ph-ui . && docker run -p 8080:80 -e API_BASE=http://host.docker.internal:8000 ph-ui`.

## Response shapes (`kind`) - read this before building a client
Every endpoint (`/query-sync` returns it directly, `/query` returns it under `result` in `/status/{id}`, `/query-stream`
sends it as the final `{"type":"result","data":...}` event) returns one JSON object whose `kind` is one of two values.
Follow-up questions use the same `thread_id` and return the same shapes.

**1. `kind: "answer"`** - a book answer (every first message, and every follow-up question). The assignment's three keys
are always present:
```json
{"kind": "answer",
 "question": "...", "answer": "...",
 "supporting_chunks": [{"chunk_id": "chapter_xi_necessity_for_pure_air_and_ho_01", "page": 33}],
 "confidence": 0.84, "faithfulness": 1.0, "uncertainty": "...", "evidence": [...], "sentences": [...],
 "unsupported_claims": [], "thread_id": "...", "tools_used": [...], "learning_recorded": false}
```
If the book does not cover the question: `answer` = "The book does not cover this question.", `supporting_chunks` = `[]`,
`confidence` = 0.

**2. `kind: "feedback_ack"`** - the user's message was *only* feedback ("thanks, but too long", a thumbs-down with a
comment) and asked nothing new. No book search happens; the agent acknowledges in one sentence and proposes a lesson for
human review (see "Learning from feedback"). `supporting_chunks` is `[]`, `confidence` is `null`, and `faithfulness`,
`sentences`, `unsupported_claims` are absent:
```json
{"kind": "feedback_ack", "question": "(feedback)" or the user's text, "answer": "Got it - I'll keep future answers shorter.",
 "supporting_chunks": [], "confidence": null, "uncertainty": "", "evidence": [], "thread_id": "...", "learning_recorded": true}
```
A message with feedback **and** a new question is answered normally (`kind: "answer"`) and the lesson is still recorded.
Clients must therefore check `kind` (and handle `confidence: null`) instead of assuming every reply is a book answer.
How the kind is decided: a small LLM classifier labels each follow-up as `question`, `feedback_only` or `both`
(`app/utils/turnClassifier.py`); a request with only the `feedback` field is always `feedback_only`. `submit_answer`
enforces it in code: an `answer` is rejected for a feedback-only message and a `feedback_ack` for a message with a question.
Check by hand: `uv run python test/test_format.py chat` (expects answer, answer, feedback_ack) or `... all`
(format + latency of the async, sync and stream endpoints).

## Approach
1. **OCR** - Azure Document Intelligence `prebuilt-layout`, in 2-page batches (free-tier limit), each batch cached
   (Azure Blob, keyed by file SHA-256 + batch) so re-ingesting or resuming costs no quota. Paragraphs come back with roles:
   running headers/footers/page numbers are dropped, `[Pg N]` markers stripped, the Contents pages and the back-of-book
   Index are excluded, and `CHAPTER <n>` + title lines are merged so chapter/section structure survives.
2. **Chunking** - by paragraph, packed to ~450 tokens (max 700, tiktoken cl100k), never crossing a chapter/section.
   `chunk_id` = slug of chapter/section + counter (e.g. `chapter_xi_necessity_for_pure_air_and_ho_02`); page kept.
   162 chunks.
3. **Embeddings / store** - `text-embedding-3-small` (1536-d) in Supabase Postgres: pgvector HNSW + generated `tsvector`
   (GIN). Retrieval = SQL function `ph_hybrid_search` fusing both rankings with Reciprocal Rank Fusion.
4. **Agent** (`app/utils/bookTools.py`) - `create_deep_agent` with:
   - `search_book` (hybrid retrieval, k<=12) and `submit_answer` (the only way to finish). `submit_answer` rejects chunk_ids
     that were never retrieved, and if no chunk supports the answer it replaces the answer with
     "The book does not cover this question." (verified: an off-topic question no longer leaks outside knowledge).
   - **Skills** (`app/agent_files/skills/`, read-only, loaded once): `book-qa`, `multi-part-reasoning` (decompose, delegate
     to the `evidence-researcher` subagent, synthesize - for question 3).
   - **Memory** (Azure Blob). `memories/AGENTS.md` = the standing rules; it is created from the bundled seed
     (`app/agent_files/memory_seed/AGENTS.md`) **once, at first deployment**, after which the Blob copy is the live one
     (read-only to the agent; changed only by a human via `scripts/memory_sync.py pull|push|reset`). The agent can only
     *propose* lessons with `record_learning`, which appends to a **write-only review inbox**
     (`learned/learned_notes.md`): no filesystem path to it, never read back, never in a prompt -> no prompt-injection path.
   - **Checkpointing** - Postgres checkpointer (in-memory fallback); same `thread_id` = multi-turn chat (verified).
   - **RubricMiddleware** - a grader can send the agent back to revise (grounded, complete, concise).
5. **Learning from feedback** (human-in-the-loop). Lessons are proposed only on a user feedback signal, never on a
   chat's first message:
   - **Explicit feedback:** the user says so - a correction ("wrong chapter"), a preference ("shorter"), "remember ...",
     or thumbs up/down + comment through the optional `feedback: {rating, comment}` field.
   - **Implicit feedback:** the user asks the same question again, rephrases it, or asks for clarification - the earlier
     answer probably fell short. Repeats are detected in code (embedding similarity >= 0.88 against earlier questions in
     the thread -> a `[SIGNAL]` hint); clarification requests are judged by the model.
   Each inbox entry records the trigger (explicit/implicit), thread, the user's words and a one-sentence lesson.
   A human reviews them (`scripts/show_learned_notes.py`) and merges good ones into the live `AGENTS.md`.
   **Offline improvement skill:** `dev_skills/improve-agent/SKILL.md` lets any coding agent (Claude Code, Copilot, ...)
   run that review: cluster the lessons, propose minimal edits to AGENTS.md / runtime skills, and re-score against
   approved past-good examples (`eval/golden_examples.json`, `scripts/eval_golden.py`) before the human pushes the change.
   It is not part of the app image and never runs inside the chatbot.
6. **Prompt** - system prompt + AGENTS.md memory + skills; the model only sees book text via tool results.

## Confidence and uncertainty (bonus)
`confidence = model_confidence x faithfulness`. Faithfulness comes from an independent LLM-as-judge pass
(`app/utils/groundingCheck.py`) that splits the answer into sentences and marks each supported / unsupported by the cited
chunks only. The result carries `sentences` (per-sentence `supported` flag, for highlighting uncertain text in a UI),
`unsupported_claims`, and the model's own `uncertainty` note. Off-topic questions get no citations and confidence 0.
Limits: the judge is itself an LLM (can be harsh on meta-sentences or lenient on paraphrase); not a human-validated metric.
Correctness is evaluated by (a) citation validity (ids must exist), (b) faithfulness above, (c) manual review vs. the book.

## Tracing and monitoring (bonus, implemented)
Langfuse via a per-run `CallbackHandler` (built after Celery's fork, flushed in `finally`). Each run is a trace with
`session_id = thread_id` and tag `public-health-qa`, containing every LLM call (model name/version, prompts), tool call
(`search_book` query -> returned chunk_ids), subagent run, rubric grading and the grounding judge. Link from answer to
evidence: the response includes `thread_id`, `supporting_chunks`, `evidence` and `tools_used`; the checkpoint history in
Postgres holds the full transcript per thread. Metrics available in Langfuse: latency, tokens, cost per trace; planned
alerts on faithfulness < 0.5 and "does not cover" rate.

## Assumptions, limits, known failures
- Single book; retrieval is not scoped per document yet.
- OCR: a few chapter headings lost their number in OCR (title kept). Chunk quality was inspected by hand, not scored.
- No separate reranker: the agent judges relevance and can re-search. Q3-style synthesis questions vary run to run
  (sometimes the subagent is used, sometimes two searches); `gpt-5.4-mini` was clearly better than `gpt-4o-mini`
  (the latter produced muddled Q3 answers and 1.0 confidence).
- The agent sometimes finishes without `submit_answer`; the harness nudges it up to twice.
- Learning loop is human-in-the-loop: lessons only take effect after manual review; implicit-feedback detection only catches near-identical repeats (clarification requests rely on the model); no auth or rate limiting yet.
- Model confidence is still optimistic; the faithfulness factor pulls it down but run-to-run variance exists.
