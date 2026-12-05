"""Manually check each endpoint returns the assignment's JSON format, and time it. Needs `docker compose up -d`.
Run: [API_BASE=https://your-app.azurewebsites.net] uv run python test/test_format.py [async|sync|stream|chat|all] ["your question"]      (default: all)
`chat` = 3-turn conversation: answer, follow-up answer, pure feedback -> expects kinds answer, answer, feedback_ack."""
import json, sys, time
import httpx

import os
B = os.getenv("API_BASE", "http://localhost:8000").rstrip("/") + "/api/v1"   # API_BASE=https://<app>.azurewebsites.net to test the deployment
mode = sys.argv[1] if len(sys.argv) > 1 else "all"
q = sys.argv[2] if len(sys.argv) > 2 else "What are the main ways to fight disease germs according to the book?"


def run_async():
    tid = httpx.post(f"{B}/query", json={"question": q}).json()["task_id"]
    while (s := httpx.get(f"{B}/status/{tid}").json())["status"] not in ("success", "failure"):
        time.sleep(1)
    return s["result"] if s["status"] == "success" else sys.exit(f"FAILED: {s}")


def run_sync():
    return httpx.post(f"{B}/query-sync", json={"question": q}, timeout=300).json()


def run_stream():
    with httpx.stream("POST", f"{B}/query-stream", json={"question": q}, timeout=300) as r:
        for line in r.iter_lines():
            if line.startswith("data: "):
                ev = json.loads(line[6:])
                if ev["type"] == "result":
                    return ev["data"]
                if ev["type"] == "error":
                    sys.exit(f"FAILED: {ev}")


def check(name, fn, show):
    t = time.time()
    r = fn()
    secs = time.time() - t
    req = {"question": r.get("question"), "answer": r.get("answer"), "supporting_chunks": r.get("supporting_chunks")}
    ok = (isinstance(req["question"], str) and isinstance(req["answer"], str)
          and isinstance(req["supporting_chunks"], list)
          and all({"chunk_id", "page"} <= set(c) for c in req["supporting_chunks"]))
    print(f"\n=== {name} ===")
    if show:
        print(json.dumps(req, indent=2, ensure_ascii=False))
    print(f"{'FORMAT OK' if ok else 'FORMAT BAD'} | {len(req['supporting_chunks'])} chunks | "
          f"total latency {secs:.1f}s | extra keys: {len(set(r) - set(req))}")
    return ok


def run_chat():
    tid, kinds = None, []
    for text in [q, "And how does that relate to germs?", "Thanks, but that was too long."]:
        r = httpx.post(f"{B}/query-sync", json={"question": text, "thread_id": tid}, timeout=300).json()
        tid = r["thread_id"]
        kinds.append(r["kind"])
        has_keys = all(k in r for k in ("question", "answer", "supporting_chunks"))
        print(f"  Q: {text}")
        print(f"     kind={r['kind']} chunks={len(r['supporting_chunks'])} confidence={r['confidence']} required_keys={has_keys}")
        print(f"     A: {r['answer'][:110]}")
    return kinds == ["answer", "answer", "feedback_ack"]


runs = {"async": run_async, "sync": run_sync, "stream": run_stream}
if mode == "chat":
    t = time.time(); ok = run_chat()
    print("CHAT OK" if ok else "CHAT BAD (expected kinds: answer, answer, feedback_ack)", f"| {time.time() - t:.1f}s")
    sys.exit(0 if ok else 1)
names = list(runs) if mode == "all" else [mode]
results = [check(n, runs[n], show=(mode != "all")) for n in names]
sys.exit(0 if all(results) else 1)
