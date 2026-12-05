# AI-assisted development log

**Tool:** Claude Code (CLI) driving the whole build, plus the LangChain docs MCP for `deepagents` API details and the
sibling repo `extraction-deepagent` as the convention reference. I owned decisions, ran the manual test scripts and committed.

## Workflow / representative prompts
- "Mirror extraction-deepagent conventions; every API sync + async; use uv; ADI is always the OCR."
- "Test small samples before the full book." -> 2-5 page samples before the 123-page run.
- "Use deepagents' full potential: memory, checkpointing, skills, Langfuse like our extraction agent."
- "Memory should be read/write on Blob; skills read-only, loaded once."

## Generated components
OCR + batching + cache (`adiExtractor.py`, `ocrCache.py`), chunker, schema + hybrid-search SQL, ingest/delete/status/cancel
APIs (FastAPI + Celery), Docker, the deepagents harness (`bookTools.py`, `harness.py`), Blob memory backend,
grounding judge, skills/memory files, test scripts, README.

## Validation performed
- Small PDF samples, then full book (123 pages -> 162 chunks); chunk text inspected by hand.
- Retrieval checked per assignment question before adding the agent.
- `test/test_query.py` (sync + async through Docker/Celery) and `test/test_features.py`: multi-turn, agent memory write,
  Langfuse traces found by session id, off-topic refusal.
- Compared `gpt-4o-mini` vs `gpt-5.4-mini` on the three questions.

## Corrections to AI-generated output
- Contents and Index pages were being ingested and chapter labels were wrong -> regex/logic fixes, re-ingest (free via cache).
- A shell/python heredoc turned `\b` into a backspace in two regexes, silently disabling the Contents filter; found with
  `cat -v`, fixed with the editor tool. Rule added to CLAUDE.md.
- Reference `BlobBackend.write` refused overwrites -> rewrote it so the agent can rewrite memory; deepagents memory needs
  `download_files`/`upload_files`, which the reference never implemented (run crashed until added).
- Off-topic question was answered from outside knowledge ("France won...") -> `submit_answer` now forces a refusal when no chunk supports it.
- Model confidence was ~1.0 regardless -> added independent faithfulness judge.
- Langfuse's old `/api/public/traces` endpoint returns 410 -> verification uses `/api/public/v2/observations`.
- Windows default encoding broke `answers.json` writing -> explicit UTF-8.
- Agent edited the wrong memory section despite the prompt -> split into read-only `AGENTS.md` + a write-only learning inbox (`record_learning`), reviewed by a human (the user's design: removes the prompt-injection path).
- Agent recorded a 'lesson' on a chat's very first message despite the policy -> deterministic gate (no learning without prior turns/feedback).
- Answers leaked internal wording in `uncertainty` and chunk ids in answer text -> prompt rules + tool docstring.
- Rules file was re-synced from code every run, silently overriding human edits -> seeded once only; `scripts/memory_sync.py` for human push/pull.
- Added `dev_skills/improve-agent/` (offline skill for a coding agent) + golden examples + eval script for the improve-from-feedback loop.
- A pure-feedback chat turn ("thanks, but too long") was answered with a book search instead of an acknowledgement (prompt-only rule failed) -> small turn classifier + `submit_answer` rejects the wrong `kind`; response shapes documented in README/CLAUDE.md.
- Heredoc edits again turned `\n` inside f-strings into real newlines and crashed the container (caught by logs after a health-wait hang) -> use the editor tool for string edits; wait loops now have a timeout.
- Deploy: moved worker into the app container (`start.sh` runs Celery + uvicorn; Redis stays a sidecar); `Dockerfile.dev` keeps the API-only image for docker compose. Verified locally with the prod image + Redis sharing a network namespace (same localhost topology as App Service sidecars).
