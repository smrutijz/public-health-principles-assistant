"""Check the OpenAI chat model and embedding model both work.
Run:  uv run python test/test_llm.py
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.utils.llmHelper import build_llm, build_embeddings

llm = build_llm()
print("Chat model:", llm.model_name)
print("Reply:", llm.invoke("Say hello in five words.").content)

vec = build_embeddings().embed_query("pure air and health")
print("Embedding length:", len(vec), "(should be 1536)")
