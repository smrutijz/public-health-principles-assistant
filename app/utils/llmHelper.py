"""LLM client builder -- mirrors extraction-deepagent's app/utils/llmHelper.py
build_llm() pattern (env-var-driven, raise clearly if missing), swapped to
OpenAI per this project's provider choice.
"""

import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

load_dotenv()


def build_llm() -> ChatOpenAI:
    """Chat model for the deep-agent engine (app/rag.py). Model name is
    swappable via OPENAI_MODEL_NAME -- gpt-4o-mini by default for cost,
    gpt-4o for production answer quality."""
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise EnvironmentError("OPENAI_API_KEY is required but not set.")
    model = os.getenv("OPENAI_MODEL_NAME", "gpt-4o-mini").strip()
    return ChatOpenAI(model=model, api_key=api_key)


EMBEDDING_MODEL = "text-embedding-3-small"   # 1536 dims -- must match sql/schema.sql


def build_embeddings() -> OpenAIEmbeddings:
    """Embedding model for indexing chunks and embedding queries."""
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise EnvironmentError("OPENAI_API_KEY is required but not set.")
    return OpenAIEmbeddings(model=EMBEDDING_MODEL, api_key=api_key)
