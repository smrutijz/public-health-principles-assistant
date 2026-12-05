"""Checks the harness features end to end. Run: uv run python test/test_features.py
 1 multi-turn memory (same thread_id)   2 agent writes /memories/AGENTS.md   3 Langfuse trace arrives
 4 off-topic question -> no fabricated citations."""
import os, sys, time, base64
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import httpx
from dotenv import load_dotenv
load_dotenv()
from app.services.harness import answer_question
from app.utils.blobBackend import MemoryBackend, get_store

print("== 1 multi-turn")
a = answer_question("What does the book say about pure air?")
b = answer_question("Summarize your previous answer in one short sentence, without searching.", thread_id=a["thread_id"])
print("follow-up:", b["answer"][:200])

print("== 2 memory write")
mem = MemoryBackend(get_store())
before = mem.read("/AGENTS.md").file_data["content"]
answer_question("Please save this retrieval tip to your Learned notes in /memories/AGENTS.md using edit_file, "
                "then answer: where does the book discuss ventilation? Tip: ventilation/pure air questions are best "
                "answered from Chapter XI.")
after = mem.read("/AGENTS.md").file_data["content"]
print("memory changed:", before != after); print(after.split("## Learned notes")[-1][:400])

print("== 3 langfuse")
time.sleep(8)
auth = base64.b64encode(f"{os.environ['LANGFUSE_PUBLIC_KEY']}:{os.environ['LANGFUSE_SECRET_KEY']}".encode()).decode()
from datetime import datetime, timedelta, timezone
frm = (datetime.now(timezone.utc) - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
r = httpx.get(f"{os.environ['LANGFUSE_BASE_URL'].rstrip('/')}/api/public/v2/observations",
              params={"limit": 1000, "fromStartTime": frm, "fields": "core,basic"}, headers={"Authorization": f"Basic {auth}"})
rows = r.json().get("data", [])
traces = {}
for o in rows:
    t = traces.setdefault(o["traceId"], {"n": 0, "session": ""})
    t["n"] += 1; t["session"] = t["session"] or o.get("sessionId") or ""
print(r.status_code, len(traces), "traces; with session id:", sum(bool(t["session"]) for t in traces.values()),
      "| expected session:", a["thread_id"], "found:", any(t["session"] == a["thread_id"] for t in traces.values()))

print("== 4 off-topic")
c = answer_question("Who won the 1998 football world cup?")
print(c["answer"][:200], c["supporting_chunks"], c["confidence"])
