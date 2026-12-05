"""Ingest two PDFs: the first via the sync endpoint, the second via async.
Run it twice -- the 2nd run should show 'skipped' for both.
Needs the stack running (docker compose up -d).
Run:  uv run python test/test_ingest.py data/sample1.pdf data/sample2.pdf
"""
import os
import sys
import time

import httpx

BASE = "http://localhost:8000/api/v1"
paths = sys.argv[1:] or ["data/sample1.pdf", "data/sample2.pdf"]


def upload(endpoint: str, path: str, timeout: float = 600) -> httpx.Response:
    with open(path, "rb") as f:
        return httpx.post(f"{BASE}/{endpoint}", timeout=timeout,
                          files={"file": (os.path.basename(path), f)})


# 1st file via the sync endpoint
r = upload("ingest-sync", paths[0])
print("sync :", r.status_code, r.json())

# 2nd file via the async endpoint, then poll
r = upload("ingest", paths[-1])
print("async submitted:", r.status_code, r.json())
if r.status_code != 202:
    sys.exit(1)
task_id = r.json()["task_id"]
while True:
    s = httpx.get(f"{BASE}/status/{task_id}").json()
    print("status:", s)
    if s["status"] in ("success", "failure", "cancelled"):
        break
    time.sleep(3)
