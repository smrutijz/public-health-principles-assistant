"""Async ingest: upload sample2.pdf, get a task_id, then poll until it finishes.
Needs the stack running (docker compose up -d).
Run:  uv run python test/test_ingest_async.py
"""
import time

import httpx

BASE = "http://localhost:8000/api/v1"

with open("data/sample2.pdf", "rb") as f:
    r = httpx.post(f"{BASE}/ingest", files={"file": ("sample2.pdf", f, "application/pdf")})
print("submitted:", r.status_code, r.json())
task_id = r.json()["task_id"]

while True:
    status = httpx.get(f"{BASE}/status/{task_id}").json()
    print("status:", status)
    if status["status"] in ("success", "failure", "cancelled"):
        break
    time.sleep(3)
