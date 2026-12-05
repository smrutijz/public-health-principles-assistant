"""Delete a document (and its chunks) by filename, sync and async.
Needs the stack running (docker compose up -d).
Run:  uv run python test/test_delete.py sample1.pdf sample2.pdf
"""
import sys
import time

import httpx

BASE = "http://localhost:8000/api/v1"
names = sys.argv[1:] or ["sample1.pdf", "sample2.pdf"]

# 1st name via the sync endpoint
print("sync :", httpx.delete(f"{BASE}/documents-sync", params={"filename": names[0]}).json())

# 2nd name via the async endpoint, then poll
r = httpx.delete(f"{BASE}/documents", params={"filename": names[-1]}).json()
print("async submitted:", r)
while True:
    s = httpx.get(f"{BASE}/status/{r['task_id']}").json()
    print("status:", s)
    if s["status"] in ("success", "failure", "cancelled"):
        break
    time.sleep(1)
