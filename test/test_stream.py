"""Streaming + feedback demo (needs `docker compose up -d`). Run: uv run python test/test_stream.py
1 question  2 SAME question again (implicit feedback)  3 explicit feedback in chat  4 structured thumbs-down.
Proposed lessons stay in the Blob inbox (see scripts/show_learned_notes.py). Pass --restore to undo them afterwards."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import httpx
from app.utils.blobBackend import get_store
from app.utils.bookTools import LEARNED_KEY

BASE = "http://localhost:8000/api/v1"
store = get_store()
original = store.get(LEARNED_KEY)


def ask(**body):
    final = None
    with httpx.stream("POST", f"{BASE}/query-stream", json=body, timeout=300) as r:
        for line in r.iter_lines():
            if not line.startswith("data: "):
                continue
            ev = json.loads(line[6:])
            if ev["type"] == "started" and ev.get("repeat_signal"):
                print("   [repeat detected, similarity", ev["repeat_signal"], "]")
            elif ev["type"] == "tool_call":
                print(f"   [{ev['agent']}] -> {ev['name']} {json.dumps(ev['args'], ensure_ascii=False)[:100]}")
            elif ev["type"] == "result":
                final = ev["data"]
            elif ev["type"] == "error":
                print("   ERROR", ev["error"])
    print("   ANSWER:", final["answer"][:200], "| learning_recorded", final["learning_recorded"])
    return final


try:
    print("1) question"); a = ask(question="What does the book say about pure air?"); tid = a["thread_id"]
    print("2) same question again"); ask(question="What does the book say about pure air?", thread_id=tid)
    print("3) explicit feedback"); ask(question="Too long. Keep answers to two sentences.", thread_id=tid)
    print("4) thumbs-down"); ask(feedback={"rating": "down", "comment": "Cited the wrong chapter"}, thread_id=tid)
    print("\n--- review inbox ---"); print((store.get(LEARNED_KEY) or b"(empty)").decode("utf-8"))
finally:
    if "--restore" in sys.argv:
        if original is None:
            try: store.c.delete_blob(LEARNED_KEY)
            except Exception: pass
        else:
            store.put(LEARNED_KEY, original)
        print("inbox restored")
    else:
        print("inbox kept in Blob -> uv run python scripts/show_learned_notes.py [--clear]")
