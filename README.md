# Public Health Principles Assistant

A chatbot that answers questions about the scanned 123-page book *Principles of Public Health* (Project Gutenberg),
using only the book's text and citing the pages it used.

**Pipeline:** scanned PDF -> OCR (Azure Document Intelligence) -> chunking -> embeddings in Postgres/pgvector ->
LangChain `deepagents` agent (hybrid retrieval, grounded answer, confidence) -> FastAPI (sync, async, streaming) -> chat UI.

Required answer shape (every endpoint returns at least this):
```json
{"question": "...", "answer": "...", "supporting_chunks": [{"chunk_id": "chapter_xi_necessity_for_pure_air_and_ho_01", "page": 33}]}
```
Answer function: `app.services.harness.answer_question(question, thread_id=None) -> dict`.
Sample output for the three assignment questions: `outputs/answers.json`.

**Author:** Smruti (Sam) Satpathy - smrutijz@hotmail.com - [GitHub](https://github.com/smrutijz/public-health-principles-assistant) -
Docker Hub: [API](https://hub.docker.com/r/smrutijz/public-health-principles-assistant),
[UI](https://hub.docker.com/r/smrutijz/public-health-principles-assistant-ui)

## Architecture
![Architecture](docs/architecture.png)

Source: `docs/architecture.svg` (editable; re-export to PNG with a browser screenshot).

## Run locally
```
uv sync
cp .env.example .env                       # fill in the keys
uv run python scripts/apply_schema.py      # create tables + search function
docker compose up -d --build               # redis + api (:8000) + celery worker + ui (:8080)
uv run python scripts/ingest_async.py      # ingest the book (OCR is cached, re-runs are free)
```
- Chat UI: http://localhost:8080 - API docs: http://localhost:8000/docs
- Code is baked into the images: after editing `app/` run `docker compose up -d --build`; after editing `.env` run `docker compose up -d`.
  `ui/index.html` is mounted live (edit + refresh).
- Compose builds `Dockerfile.dev` (API only) and `Dockerfile.ui.dev` (UI). Production images are `Dockerfile` and `Dockerfile.ui`.

### Manual tests (each is one simple script)
| Script | What it checks |
|---|---|
| `test/test_query.py [sync\|async]` | the three assignment questions, writes `outputs/answers.json` |
| `test/test_format.py [async\|sync\|stream\|chat\|all]` | required JSON shape + latency per endpoint; `chat` = answer, answer, feedback_ack. `API_BASE=<url>` tests a deployment |
| `test/test_features.py` | multi-turn, memory write, Langfuse, off-topic |
| `test/test_stream.py` | streaming steps + feedback -> learned-notes inbox (`--restore` undoes) |
| `test/test_ui.py` | the calls the UI makes, through the UI's nginx (`UI_BASE=<url>` for a deployment) |
| `test/ui_test_scenarios.md` | 18 manual browser scenarios |

## API
Every API has a sync and an async (Celery) version; queries also have a streaming one.

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/query-sync` | answer and wait; returns the JSON directly |
| `POST /api/v1/query` | async: 202 + `task_id`; poll `GET /api/v1/status/{task_id}` |
| `POST /api/v1/query-stream` | SSE: `started`, live `tool_call`/`tool_result` steps, then `result` (or `error`) |
| `GET /api/v1/thread/{thread_id}` | past turns of a chat (used by the UI to resume a session) |
| `POST /api/v1/ingest-sync`, `/ingest` | OCR + chunk + embed a PDF |
| `DELETE /api/v1/documents-sync`, `/documents` | delete a document by filename |
| `GET /api/v1/status/{id}`, `POST /api/v1/cancel/{id}` | task status / cooperative cancel |
| `GET /`, `GET /health` | info (contact, links), health |

Query request: `{"question": "...", "thread_id": "...", "feedback": {"rating": "up|down", "comment": "..."}, "regenerate": false}`.
Needs a `question` and/or `feedback`. The same `thread_id` = one multi-turn conversation. `regenerate: true` re-asks
without counting as implicit feedback (used by the UI's Regenerate button).

## Response shapes (`kind`) - read this before building a client
Every query endpoint (`/query-sync` directly, `/query` under `result` in `/status/{id}`, `/query-stream` as the final
`{"type":"result","data":...}` event) returns one object whose `kind` is one of two values.

**1. `kind: "answer"`** - a book answer (every first message and every follow-up question). The three required keys are always present:
```json
{"kind": "answer", "question": "...", "answer": "...",
 "supporting_chunks": [{"chunk_id": "...", "page": 33}],
 "confidence": 0.84, "faithfulness": 1.0, "uncertainty": "...", "evidence": [...], "sentences": [...],
 "unsupported_claims": [], "thread_id": "...", "tools_used": [...], "learning_recorded": false}
```
If the book does not cover the question: `answer` = "The book does not cover this question.", `supporting_chunks` = `[]`, `confidence` = 0.

**2. `kind: "feedback_ack"`** - the message was *only* feedback ("thanks, but too long", a thumbs-down). No book search;
one-sentence acknowledgement; `supporting_chunks` = `[]`, `confidence` = `null`, and no `faithfulness`/`sentences`.
A message with feedback **and** a question is answered normally (`kind: "answer"`) and the lesson is still recorded.
Clients must check `kind` and handle `confidence: null`. The kind is decided by a small LLM classifier
(`app/utils/turnClassifier.py`: question | feedback_only | both) and enforced in code by `submit_answer`.

## Chat UI (`ui/`)
A static page + nginx that proxies `/api/` to the API (same origin, so no CORS; SSE is unbuffered).
- Claude-style layout; left sidebar with author contact, GitHub, Docker images and the author's Telegram bot QR.
- **Stream** toggle: on = `/query-stream` (live "Searching the book: ..." steps), off = `/query-sync`.
- **One session per page load:** the session id (thread id) is shown in the header; a refresh creates a new one. Paste an
  old id to resume - history is reloaded from `GET /api/v1/thread/{id}`. "New chat" resets to the welcome screen with a new id.
- Per answer: confidence badge, page chips (click = cited text, click again or Close), uncertainty note, amber highlight on
  sentences the grounding judge could not support, 👍/👎, **Regenerate**, **Edit** (puts your last question back in the box).

## Approach
1. **OCR** - Azure Document Intelligence `prebuilt-layout`, 2-page batches (free-tier limit), each batch cached (Azure Blob,
   keyed by file SHA-256 + batch) so re-ingesting costs no quota. Paragraph roles are used: running headers/footers/page
   numbers are dropped, `[Pg N]` marks stripped, the Contents pages and the back-of-book Index excluded, and
   `CHAPTER <n>` + title lines merged so chapter structure survives.
2. **Chunking** - by paragraph, packed to ~450 tokens (max 700, tiktoken cl100k), never crossing a chapter/section.
   `chunk_id` = slug of chapter/section + counter (e.g. `chapter_xi_necessity_for_pure_air_and_ho_02`); page kept. 162 chunks.
3. **Embeddings / store** - `text-embedding-3-small` (1536-d) in Postgres: pgvector HNSW + generated `tsvector` (GIN).
   Retrieval = SQL function `ph_hybrid_search` fusing both rankings with Reciprocal Rank Fusion.
4. **Agent** (`app/utils/bookTools.py`) - `create_deep_agent` (model `gpt-5.4-mini`) with:
   - tools `search_book` (hybrid retrieval, k<=12), `submit_answer` (the only way to finish; rejects chunk_ids that were
     never retrieved; with no supporting chunk it replaces the answer with "The book does not cover this question."), and
     `record_learning` (see below);
   - **skills** (`app/agent_files/skills/`, read-only): `book-qa`, `multi-part-reasoning` (decompose, delegate to the
     `evidence-researcher` subagent, synthesize - for question 3);
   - **memory** `memories/AGENTS.md` in Azure Blob: the standing rules. Created from the bundled seed
     (`app/agent_files/memory_seed/AGENTS.md`) **once, at first deployment**; afterwards the Blob copy is live and changed only
     by a human (`scripts/memory_sync.py pull|push|reset`);
   - **checkpointing** - Postgres checkpointer (in-memory fallback); same `thread_id` = multi-turn chat;
   - **RubricMiddleware** - a grader can send the agent back to revise (grounded, complete, concise).
5. **Learning from feedback (human-in-the-loop)** - the agent can only *propose* lessons, via `record_learning`, which appends to a
   **write-only review inbox** (`learned/learned_notes.md`): it has no filesystem path to it and never reads it back, so
   user text can never become instructions (no prompt-injection path). Lessons are proposed only on a user feedback signal,
   never on a chat's first message:
   - *explicit*: a correction, a preference, "remember ...", or thumbs + comment via the `feedback` field;
   - *implicit*: the user asks the same question again (embedding similarity >= 0.88 within the thread, detected in code) or
     asks for clarification (judged by the model). UI Regenerate is not counted.
   A human reviews the inbox (`scripts/show_learned_notes.py`) and merges good lessons into the live `AGENTS.md`.
   **Offline improvement:** `dev_skills/improve-agent/SKILL.md` lets any coding agent cluster the lessons, propose minimal
   edits and re-score against approved past-good examples (`eval/golden_examples.json`, `scripts/eval_golden.py`). It is not
   part of the app image and never runs inside the chatbot.
6. **Prompt** - system prompt + AGENTS.md memory + skills; the model sees book text only through tool results.

## Confidence and uncertainty (bonus)
`confidence = model_confidence x faithfulness`. Faithfulness comes from an independent LLM-as-judge pass
(`app/utils/groundingCheck.py`) that splits the answer into sentences and marks each supported / unsupported by the cited
chunks only. The response carries `sentences` (per-sentence `supported` flag, which the UI shows as amber highlights),
`unsupported_claims`, and the model's own `uncertainty` note. Off-topic questions get no citations and confidence 0.
Limits: the judge is itself an LLM (can be harsh on meta-sentences or lenient on paraphrase); not a human-validated metric.

## Tracing and monitoring (bonus)
Langfuse via a per-run `CallbackHandler` (built after Celery's fork, flushed in `finally`). Each run is a trace with
`session_id = thread_id` and tag `public-health-qa`, containing every LLM call (model, prompts), tool call (`search_book`
query -> returned chunk_ids), subagent run, rubric grading and the grounding judge. Answer -> evidence link: the response
carries `thread_id`, `supporting_chunks`, `evidence` and `tools_used`; the Postgres checkpoint holds the full transcript per thread.
Latency, tokens and cost per trace are in Langfuse; planned alerts: faithfulness < 0.5 and "does not cover" rate.

## Deploy (Azure App Service for Containers)
Two web apps, two images, both built by GitHub Actions on push to `main` and pushed to Docker Hub (secret `DOCKERHUB_TOKEN`):

| App | Workflow | Image | App settings |
|---|---|---|---|
| API | `docker-publish.yml` | `smrutijz/public-health-principles-assistant` | all `.env` values, `WEBSITES_PORT=8000`, `REDIS_BROKER=redis://localhost:6379/0`, `REDIS_BACKEND=redis://localhost:6379/1` |
| UI | `docker-publish-ui.yml` (only when `ui/**` / `Dockerfile.ui` change) | `smrutijz/public-health-principles-assistant-ui` | `API_BASE=<api url>` (required; trailing slash tolerated), `WEBSITES_PORT=80` |

- **API app:** main container = the API image with an EMPTY startup command; its `start.sh` runs the Celery worker (background)
  and uvicorn (foreground), so no separate worker container is needed. The only sidecar is `redis:7` on port 6379 (shares `localhost`).
  If either process dies the container exits and App Service restarts it. Uploads and the OCR cache in the container are lost on
  restart (the OCR cache is also in Blob when `AZURE_STORAGE_*` is set). Redis in a sidecar is ephemeral (task results vanish on restart).
- **UI app:** one container, no sidecar. Missing/invalid `API_BASE` stops the container with a clear error in the log.
- **Plan:** do not use Free (F1) for both apps - F1 has daily quotas shared by every app on the plan; when exceeded Azure
  stops them all (`QuotaExceeded`, HTTP 403 "Site Disabled"). Use Basic (B1) or higher.

## Assumptions, limits, known failures
- Single book; retrieval is not scoped per document yet.
- OCR: a few chapter headings lost their number in OCR (title kept). Chunk quality was inspected by hand, not scored.
- No separate reranker: the agent judges relevance and can re-search. Synthesis questions (Q3) vary run to run
  (faithfulness ~0.6-0.67: the "better together" link is inferred, not stated); citation count varies between runs.
- The agent sometimes finishes without `submit_answer` (the harness nudges it up to twice) or calls it twice (history keeps the last).
- Latency is 17-30 s per question.
- Learning loop is human-in-the-loop: lessons only take effect after manual review; implicit-feedback detection only catches
  near-identical repeats and model-judged clarification requests.
- `thread_id` is not a secret and there is no auth or rate limiting yet (planned: `X-API-Key`), so anyone with a thread id can
  continue that chat and anyone with the UI URL can spend LLM calls.
- Resumed sessions reload text and citations, not confidence or highlights.
