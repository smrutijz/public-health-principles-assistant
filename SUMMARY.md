# Public Health Principles Assistant: Executive Summary

**Author:** Smruti (Sam) Satpathy, smrutijz@hotmail.com

## What this is

A chatbot that answers questions about the scanned book *Principles of Public Health* and shows exactly which pages the answer came from. If the book does not cover a question, it says so instead of guessing.

**Live app:** https://wap-ui-public-health-principles-assistant-d5eehvcjcjgactar.southindia-01.azurewebsites.net/
**API docs:** https://wap-api-public-health-principles-assistant-f0gtepathuaua0e8.southindia-01.azurewebsites.net/docs
**Code:** https://github.com/smrutijz/public-health-principles-assistant

## How it works, in plain words

1. **Reading the book.** The PDF is a scan, so Azure Document Intelligence reads the pages. Headers, footers and the index are dropped. The 123 pages become 162 small passages that never cross a chapter boundary.
2. **Finding the right passages.** Each passage is stored in Postgres (Supabase) twice: as a meaning vector and as searchable text. A question is matched both ways and the two rankings are merged.
3. **Writing the answer.** An AI agent searches the book, then must submit its answer together with the passages it used. The system refuses any citation the agent never actually retrieved.
4. **Checking the answer.** Every sentence is judged against only the passages it cites. Sentences the book does not support are highlighted in the UI, and the answer gets a confidence score.

## Where it goes past the brief

- **A quality gate.** The agent works against a written rubric and cannot finish until the answer meets it. It gets two revision rounds at most.
- **Confidence you can explain.** Score = the model's own confidence x the share of sentences the book supports. Weak sentences are shown in amber.
- **A bot that learns, safely.** When a user pushes back, repeats a question, or rates an answer down, the agent writes a lesson into a private inbox. It never reads that inbox back, so nobody can inject instructions through it. A human reviews the lessons and decides what becomes a rule.
- **Improvement from a golden set.** A small set of reference questions and a script score the agent, so any coding assistant can tune the rules and prove the change helped.
- **End to end tracing.** Every question is a Langfuse trace, grouped by chat session, linking the prompt, the retrieved passages, the model version and the final answer.
- **Three ways to ask.** Instant, background job with polling, and live streaming. The streaming one shows each step as it happens.
- **A proper chat UI.** Streaming toggle, a session id you can paste to resume or regenerate, page chips that open the cited text, thumbs up and down, and a sidebar with contact details and a Telegram bot QR code.
- **Independent delivery.** The API and the UI are separate images with separate GitHub Actions pipelines, pushed to Docker Hub and deployed as two Azure App Services. A single `docker compose up` runs everything locally.
- **Tested.** Scripts for every feature, a 12 check UI test, and 18 manual browser scenarios.

## Honest limits

- Answers are only as good as the OCR and the retrieved passages.
- Confidence is judged by another model, so it is a guide and not a proof.
- Quality varies a little from run to run. Answers take roughly 17 to 30 seconds.
- API key authentication is planned but not added yet.

## Where to look

| What | File |
| --- | --- |
| Approach, OCR, chunking, retrieval, prompts, setup | [README.md](README.md) |
| How AI tools were used, prompts, validation, corrections | [skills.md](skills.md) |
| Working notes and design decisions | [CLAUDE.md](CLAUDE.md) |
| Architecture diagram | [docs/architecture.png](docs/architecture.png) |
| Agent, tools, rubric, subagent | [app/utils/bookTools.py](app/utils/bookTools.py) |
| Answer pipeline, tracing, thread history | [app/services/harness.py](app/services/harness.py) |
| Question to answer function | [app/services/harness.py](app/services/harness.py) (`answer_question`) |
| OCR | [app/utils/adiExtractor.py](app/utils/adiExtractor.py) |
| Chunking | [app/utils/chunking.py](app/utils/chunking.py) |
| Database schema and hybrid search | [sql/schema.sql](sql/schema.sql) |
| Confidence and sentence checks | [app/utils/groundingCheck.py](app/utils/groundingCheck.py) |
| Agent rules (starting memory) | [app/agent_files/memory_seed/AGENTS.md](app/agent_files/memory_seed/AGENTS.md) |
| Agent skills | [app/agent_files/skills/](app/agent_files/skills/) |
| Golden questions and scoring | [eval/golden_examples.json](eval/golden_examples.json), [scripts/eval_golden.py](scripts/eval_golden.py) |
| Skill for improving the agent offline | [dev_skills/improve-agent/SKILL.md](dev_skills/improve-agent/SKILL.md) |
| API endpoints | [app/api/v1/query.py](app/api/v1/query.py) |
| Chat UI | [ui/index.html](ui/index.html) |
| Docker images | [Dockerfile](Dockerfile), [Dockerfile.ui](Dockerfile.ui), [docker-compose.yml](docker-compose.yml) |
| CI/CD pipelines | [.github/workflows/](.github/workflows/) |
| Tests | [test/](test/), [test/ui_test_scenarios.md](test/ui_test_scenarios.md) |
