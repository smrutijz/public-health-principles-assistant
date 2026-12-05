"""Upload ONE file through the async endpoint and wait for it to finish.
Needs the stack running (docker compose up -d).
Run:  uv run python scripts/ingest_async.py "path/to/file.pdf"
"""
import os
import sys
import time

import httpx

BASE = "http://localhost:8000/api/v1"
DEFAULT = ("C:/Users/smrut/Downloads/MR_Assignment_Principal_DS_v2/"
           "MR_Assignment_Principal_DS_v2/Principles of Public Health.pdf")
path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT

with open(path, "rb") as f:
    r = httpx.post(f"{BASE}/ingest", timeout=300,
                   files={"file": (os.path.basename(path), f)})
print("submitted:", r.status_code, r.json())
if r.status_code != 202:
    sys.exit(1)

task_id = r.json()["task_id"]
start, last = time.time(), None
while True:
    s = httpx.get(f"{BASE}/status/{task_id}").json()
    if s["status"] != last:                      # print only when the state changes
        print(f"[{time.time() - start:5.0f}s] {s}")
        last = s["status"]
    if s["status"] in ("success", "failure", "cancelled"):
        break
    time.sleep(5)
print(f"finished in {time.time() - start:.0f}s")
