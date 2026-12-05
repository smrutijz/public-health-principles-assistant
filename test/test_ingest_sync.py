"""Sync ingest: upload sample1.pdf and wait for the result.
Needs the stack running (docker compose up -d).
Run:  uv run python test/test_ingest_sync.py
"""
import httpx

URL = "http://localhost:8000/api/v1/ingest-sync"

with open("data/sample1.pdf", "rb") as f:
    r = httpx.post(URL, files={"file": ("sample1.pdf", f, "application/pdf")}, timeout=600)

print(r.status_code, r.json())
