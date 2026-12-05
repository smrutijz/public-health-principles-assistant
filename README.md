# Public Health Principles Assistant

OCR + hybrid RAG pipeline over a scanned public-domain book (*Principles of
Public Health*, Project Gutenberg), answering grounded questions with cited
source chunks via a deep-agent chatbot.

## Status

🚧 Scaffolding in progress. See `app/ocr.py` for the OCR extraction module
(Azure Document Intelligence, `prebuilt-layout`) and `app/llm.py` for the
OpenAI chat-model builder. Both mirror the `build_llm()`/ADI-client patterns from the `extraction-deepagent`
project (env-var-driven, raise clearly if a required key is missing) for
consistency across projects.

## Architecture (planned)

- **OCR**: Azure Document Intelligence (`prebuilt-layout`) — structured
  paragraphs with role tags (title/sectionHeading/pageHeader/pageFooter/
  pageNumber/text) and native page numbers, so chapter/section structure
  and header/footer noise are handled by the extraction step itself.
- **Chunk + index**: Supabase (Postgres + `pgvector`) with both a vector
  column (dense, OpenAI `text-embedding-3-small`) and a `tsvector` column
  (lexical full-text search), fused via Reciprocal Rank Fusion for hybrid
  retrieval.
- **Rerank**: LLM-based listwise rerank (`gpt-4o-mini`) over the fused
  top-k before it reaches the answering model.
- **Chatbot engine**: `deepagents` (`create_deep_agent`) — a `search_book`
  retrieval tool, a planning/todo-driven decomposition for multi-theme
  questions, subagent fan-out for per-theme analysis, `RubricMiddleware`
  for grounding checks, and a `submit_answer` tool enforcing the required
  JSON output schema.
- **API**: FastAPI, `/query` endpoint, minimal static chat UI.
- **Observability**: Langfuse tracing (retrieval candidates, rerank
  scores, prompts, grounding verdicts, token usage).
- **Deployment**: Dockerfile + GitHub Actions → GHCR; deployed on an
  existing GCP VM (nginx routing configured separately).

## Setup

```bash
cp .env.example .env   # fill in Azure Document Intelligence / OpenAI / Supabase / Langfuse creds
pip install -r requirements.txt
```

Required env vars (see `.env.example` for where to get each):
`DOCUMENTINTELLIGENCE_ENDPOINT`, `DOCUMENTINTELLIGENCE_API_KEY`,
`OPENAI_API_KEY`, `OPENAI_MODEL_NAME`, `SUPABASE_URL`,
`SUPABASE_SERVICE_KEY`, `SUPABASE_DB_CONNECTION_STRING`,
`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL`.

### Sanity-check OCR before the full run

The Document Intelligence Free (F0) tier has historically capped pages per
call for some prebuilt models. Verify on a small slice first:

```bash
python scripts/test_ocr_sample.py "Principles of Public Health.pdf" 5
```

## Repo layout

```
app/
  ocr.py        # Azure Document Intelligence extraction
  llm.py        # build_llm() -- OpenAI ChatOpenAI client
  ...           # chunking.py, index.py, retrieve.py, rerank.py, rag.py, main.py (to come)
scripts/
  test_ocr_sample.py
outputs/
  answers.json  # required Q&A output, generated once the pipeline runs end-to-end
```
