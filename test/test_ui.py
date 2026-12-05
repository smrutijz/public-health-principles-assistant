"""UI-side checks, through the UI's own nginx (same URLs the browser uses). Needs `docker compose up -d`.
Run: [UI_BASE=https://your-ui.azurewebsites.net] uv run python test/test_ui.py      (default http://localhost:8080)
Browser-only checks (look, buttons, chips) are in test/ui_test_scenarios.md."""
import json, os, sys, time
import httpx

U = (os.getenv("UI_BASE") or "http://localhost:8080").rstrip("/")
A = U + "/api/v1"
fails = []


def check(name, ok, info=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name} {info}")
    if not ok:
        fails.append(name)


r = httpx.get(U + "/")
check("page loads", r.status_code == 200 and "Ask about the book" in r.text)
check("sidebar has contact + QR", "smrutijz@hotmail.com" in r.text and "telegram-qr.png" in r.text)
check("QR image served", httpx.get(U + "/telegram-qr.png").headers.get("content-type", "").startswith("image/"))
check("API reachable through the UI proxy", httpx.get(A + "/thread/none").status_code == 200)

tid = "chat_uitest" + str(int(time.time()))
q = "Why is pure air important?"
t = time.time()
r1 = httpx.post(A + "/query-sync", json={"question": q, "thread_id": tid}, timeout=300).json()
check("sync answer", r1["kind"] == "answer" and r1["supporting_chunks"], f"({time.time() - t:.0f}s)")

steps, res = [], None
with httpx.stream("POST", A + "/query-stream", json={"question": "And how does that relate to germs?", "thread_id": tid}, timeout=300) as s:
    for line in s.iter_lines():
        if line.startswith("data: "):
            ev = json.loads(line[6:]); steps.append(ev["type"])
            if ev["type"] == "result":
                res = ev["data"]
check("stream shows live steps then result", "tool_call" in steps and steps[-1] == "result", f"({len(steps)} events)")
check("follow-up keeps the session", res and res["thread_id"] == tid)

rg = httpx.post(A + "/query-sync", json={"question": q, "thread_id": tid, "regenerate": True}, timeout=300).json()
check("regenerate: no repeat signal, no lesson", rg["repeat_signal"] is None and rg["learning_recorded"] is False)

fb = httpx.post(A + "/query-sync", json={"feedback": {"rating": "down", "comment": "too long"}, "thread_id": tid}, timeout=300).json()
check("thumbs-down -> feedback_ack", fb["kind"] == "feedback_ack" and fb["supporting_chunks"] == [])

turns = httpx.get(A + f"/thread/{tid}").json()["turns"]
check("resume: history reloads (4 turns)", len(turns) == 4, f"(got {len(turns)})")
check("resume: citations carry pages", all(c["page"] for c in turns[0]["supporting_chunks"]))

off = httpx.post(A + "/query-sync", json={"question": "Who won the 2018 football World Cup?"}, timeout=300).json()
check("off-topic refused", off["supporting_chunks"] == [] and off["confidence"] == 0)

print("\nALL PASS" if not fails else f"\nFAILED: {fails}")
sys.exit(1 if fails else 0)
