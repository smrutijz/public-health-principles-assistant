# Public Health Principles Assistant

GenAI assignment: RAG chatbot over the scanned 123-page PDF "Principles of Public Health" (Project Gutenberg).
Required output per question: `{"question","answer","supporting_chunks":[{"chunk_id","page"}]}`.
Deliverables: OCR, chunking, embeddings + vector DB, grounded answers, chatbot UI at a public URL, README, `skills.md`,
answer function. Bonus: confidence score, uncertainty highlighting, tracing write-up. Author: Smruti (Sam) Satpathy.

## Conventions
- Mirror `C:\Users\smrut\code\extraction-deepagent`: `app/api/v1`, `app/services`, `app/utils` (camelCase files), `app/core`, env-var-driven builders, Celery + Redis, Docker.
- **Every API has a sync and an async (Celery) version**; queries also have a streaming (SSE) one.
- Use `uv` (never pip). Run scripts with `uv run python ...`.
- Chatbot harness: LangChain `deepagents` (`create_deep_agent`) + Langfuse tracing.
- ADI (Azure Document Intelligence `prebuilt-layout`) is always the OCR. Free tier: 2 pages/request, 500 pages/month, 30 calls/min (429s retried by the SDK).
- Defaults (`ADI_BATCH_PAGES`=2, `OCR_CACHE_DIR`) must not need to be in `.env`. Blank env values mean "use default".
- Don't hardcode MIME types; let httpx infer from the filename.
- Auth (`X-API-Key`) is deferred to the very end.
- Keep answers short. The user runs test scripts manually (one simple script per feature). Challenge the user if wrong; check the internet.
- The user commits their own work; don't commit unless asked.
- Editing via shell/python heredocs corrupts `\b`, `\n`, `\r` (they become backspace/newline/CR and have crashed the container before): use the Edit tool, or `chr(92)`. Bound every wait-for-health loop with a timeout.
- Git Bash mangles `/subscriptions/...` and `/usr/...` paths for Windows programs: prefix with `MSYS_NO_PATHCONV=1`.

## Architecture
- OCR: `app/utils/adiExtractor.py` - 2-page batches, per-batch cache `{sha256}_b2_{start}` (Azure Blob container `public-health-principles-assistant`, else local folder), page numbers shifted by batch start, partial results rejected, tenacity retry. Drops header/footer/page-number roles, `[Pg N]` marks, Contents pages, everything from the INDEX heading on. `CHAPTER <roman>` / `APPENDIX` start chapters; a bare "CHAPTER XI" is merged with the following title line.
- Chunking: `app/utils/chunking.py` - ~450 target / 700 max tokens (cl100k_base), never crosses a chapter/section, chunk_id = slug of chapter/section + counter (`p{page}_NN` fallback). 162 chunks.
- Store: Postgres (Supabase), tables `ph_documents` / `ph_chunks` (`sql/schema.sql`), pgvector `vector(1536)` HNSW + generated tsvector GIN, `ph_hybrid_search()` = RRF (k=60). Embeddings `text-embedding-3-small`. Env: `POSTGRES_DSN` (session pooler, port 5432). Chat model `gpt-5.4-mini` (`OPENAI_MODEL_NAME`; much better than gpt-4o-mini).
- Ingest/delete: `app/services/ingest.py` (dedup by SHA-256, status processing/done/failed, stale >60 min retried, cooperative cancel via Redis flag), `delete.py`. API: `POST /api/v1/ingest-sync|ingest`, `DELETE /api/v1/documents-sync|documents`, `GET /api/v1/status/{id}`, `POST /api/v1/cancel/{id}`.
- Answer pipeline: `app/services/harness.py` - `run_answer_pipeline(question, thread_id, feedback, regenerate)` generator (`started`, `tool_call`, `tool_result`, `result`), `answer_question(...)`, Celery `answer_question_task`, `thread_history(thread_id)`. `app/api/v1/query.py`: `POST /query-sync`, `/query-stream` (SSE), `/query` (async; poll `/status/{id}`), `GET /thread/{thread_id}`. `QueryRequest{question?, thread_id?, feedback?{rating,comment}, regenerate}`.
- Agent: `app/utils/bookTools.py` - tools `search_book`, `submit_answer` (rejects unseen chunk_ids; no chunks => forced "The book does not cover this question."; kind guards), `record_learning`; subagent `evidence-researcher`; `RubricMiddleware(max_iterations=2)`; Postgres checkpointer (in-memory fallback); Langfuse `CallbackHandler` per run (fork-safe) + `get_client().flush()` in `finally`; session id = thread_id, tag `public-health-qa`.
- Confidence = model_confidence x faithfulness (`app/utils/groundingCheck.py`, per-sentence LLM judge against cited chunks only). Turn kind by `app/utils/turnClassifier.py` (question | feedback_only | both).
- Memory (design, important): Azure Blob `memories/AGENTS.md` = rules, seeded ONCE from `app/agent_files/memory_seed/AGENTS.md` at first deployment, then the Blob copy is live and the agent is READ-ONLY on it (`app/utils/blobBackend.py` `MemoryBackend`; human edits via `scripts/memory_sync.py pull|push|reset`). The agent proposes lessons via `record_learning` -> WRITE-ONLY inbox `learned/learned_notes.md` (no filesystem path, never read back, never in a prompt = no prompt injection). Human reviews with `scripts/show_learned_notes.py [--clear]`. Signals: explicit (chat text or `feedback` field) or implicit (repeat question, embedding sim >= 0.88 in thread -> `[SIGNAL]`; clarification by the model); never on a thread's first message; `regenerate: true` is not feedback. Skills (`app/agent_files/skills/`) are bundled, read-only. Offline improvement for any coding agent: `dev_skills/improve-agent/SKILL.md` + `eval/golden_examples.json` + `scripts/eval_golden.py` (draft keywords need the user's review/approval).
- Entry: `app/main.py` (FastAPI with contact metadata, `GET /` info, `/health`).

## Response shapes (`kind`) - critical for any client/UI
All query endpoints return one object with `kind` (`/query-sync` top level; `/query` under `result` in `/status/{id}`; `/query-stream` final `{"type":"result","data":...}`):
- `"answer"`: always has `question`, `answer`, `supporting_chunks[{chunk_id,page}]` plus `confidence`, `faithfulness`, `uncertainty`, `evidence`, `sentences`, `unsupported_claims`, `thread_id`, `tools_used`, `learning_recorded`, `repeat_signal`. Out-of-book => "The book does not cover this question.", empty chunks, confidence 0.
- `"feedback_ack"`: message was ONLY feedback. No search; one-sentence ack; `supporting_chunks=[]`, `confidence=null`, no faithfulness/sentences. Feedback + question => normal `answer`.
- Enforced in `submit_answer` (wrong kind is rejected). Clients must check `kind` and handle `confidence: null`.

## UI (`ui/`)
Static `ui/index.html` (vanilla JS, no build) + `ui/nginx.conf.template` (proxies `/api/` to `API_BASE`, SSE unbuffered, no CORS) + `ui/15-api-base.envsh` (entrypoint script: validates/normalises `API_BASE`, stops with a clear error if missing) + `ui/telegram-qr.png`. Features: Claude-style look, left sidebar (author, GitHub, Docker images, Telegram QR), Stream toggle (`/query-stream` vs `/query-sync`), one session id per page load (refresh = new thread; paste old id to resume via `GET /thread/{id}`), New chat (same welcome screen, new id), page chips open/close cited text, confidence badge, amber unsupported sentences, thumbs, Regenerate (`regenerate: true`), Edit. XSS-safe: only `textContent` for dynamic text.

## Images, compose, deploy
- Prod API image `Dockerfile` -> `start.sh` runs Celery worker + uvicorn in ONE container (Azure: empty startup command + `redis:7` sidecar only). Dev `Dockerfile.dev` (API only) is built by `docker-compose.yml` (services redis, api :8000, worker, ui :8080 via `Dockerfile.ui.dev`, which bind-mounts `ui/index.html` and the QR).
- Prod UI image `Dockerfile.ui` (nginx). App setting `API_BASE=<api url>` (required), `WEBSITES_PORT=80`. API app: `WEBSITES_PORT=8000`.
- GitHub Actions to Docker Hub (user `smrutijz`, secret `DOCKERHUB_TOKEN`): `docker-publish.yml` -> `smrutijz/public-health-principles-assistant`; `docker-publish-ui.yml` (paths `ui/**`, `Dockerfile.ui`) -> `smrutijz/public-health-principles-assistant-ui`.
- Azure: API app `wap-api-public-health-principles-assistant` (rg `rg-smruti-ai-solution`), UI app `wap-ui-public-health-principles-assistant` (rg `DefaultResourceGroup-SEA`). Both sit on the FREE (F1) plan `asp-free-public-health-principles-assistant`: the plan hit `QuotaExceeded` (HTTP 403 "Site Disabled") for both apps; CPU metrics did not explain it, cause not confirmed. Recommended: upgrade to B1+ (`az appservice plan update ... --sku B1`; costs money, ask first). Azure app settings are the `.env` names (AZURE_STORAGE_*, DOCUMENTINTELLIGENCE_*, LANGFUSE_*, OPENAI_*, POSTGRES_DSN, REDIS_BROKER/BACKEND on localhost, WEBSITES_ENABLE_APP_SERVICE_STORAGE=false).
- Code is baked into images: after editing `app/` run `docker compose up -d --build`; after editing `.env` run `docker compose up -d`.

## Scripts / tests (run manually)
- `scripts/apply_schema.py`, `check_postgres.py`, `check_blob.py`, `ingest_async.py [file]`, `show_learned_notes.py`, `memory_sync.py`, `eval_golden.py`.
- `test/test_llm.py`, `test_search.py "<q>"`, `test_ingest.py`, `test_delete.py`, `test_cache.py`, `test_query.py [sync|async]` (writes `outputs/answers.json`), `test_features.py`, `test_stream.py` (inbox kept; `--restore` undoes), `test_format.py [async|sync|stream|chat|all]` (`API_BASE` env, default localhost:8000; chat expects answer, answer, feedback_ack), `test_ui.py` (`UI_BASE`, default localhost:8080), `ui_test_scenarios.md` (18 manual browser scenarios).
- Langfuse read API: `/api/public/v2/observations` (v3 `/traces` returns 410).

## Status
Done and verified locally (2026-12-05): ingest (123 pages -> 162 chunks), sync/async/stream queries, multi-turn, feedback loop (explicit + implicit), `feedback_ack`, off-topic refusal, thread history/resume, regenerate, UI, compose with UI, both images built by Actions. Azure API was verified (format OK for async/sync/stream/chat) before the F1 quota stop.
Remaining: get both Azure apps running (plan upgrade), then rerun `test_format.py all|chat` (`API_BASE`) and `test_ui.py` (`UI_BASE`) against the deployment; auth (`X-API-Key`) last; multi-format ingest; live cancel test; optional per-batch ingest progress; Q3 faithfulness tuning; review `eval/golden_examples.json`; `skills.md` mention of the UI.
Known weaknesses: Q3 faithfulness ~0.6-0.67; run-to-run variance (including citation count); judge is an LLM; agent sometimes calls `submit_answer` twice; latency 17-30 s; possible 404 on `/status/{id}` for a queued-but-unstarted task; `thread_id` not secret; concurrent inbox appends can race; Redis sidecar and container files are ephemeral.

## Known quirks
- Chapters XXVIII, XXX and a few others lack a number in OCR output; they keep the title only.
