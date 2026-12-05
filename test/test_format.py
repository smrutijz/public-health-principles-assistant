"""Manually check each endpoint returns the assignment's JSON format, and time it. Needs `docker compose up -d`.
Run: uv run python test/test_format.py [async|sync|stream|all] ["your question"]      (default: all)"""
import json, sys, time
import httpx

B = "http://localhost:8000/api/v1"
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


runs = {"async": run_async, "sync": run_sync, "stream": run_stream}
names = list(runs) if mode == "all" else [mode]
results = [check(n, runs[n], show=(mode != "all")) for n in names]
sys.exit(0 if all(results) else 1)
