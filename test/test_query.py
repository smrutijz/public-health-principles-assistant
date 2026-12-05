"""Ask the 3 assignment questions. Run: uv run python test/test_query.py [sync|async]   (async needs docker up)
Writes outputs/answers.json."""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

QUESTIONS = [
    "What are the main ways to fight disease germs according to the book?",
    "How does the book describe the importance of pure air and its effect on health?",
    "Based on the principles described in the book, explain why preventing germs from entering the body and "
    "maintaining a clean environment together are more effective than either measure alone in reducing disease.",
]
mode = sys.argv[1] if len(sys.argv) > 1 else "sync"
out = []
if mode == "sync":
    from app.services.harness import answer_question
    for q in QUESTIONS:
        out.append(answer_question(q))
else:
    import httpx
    B = "http://localhost:8000/api/v1"
    for q in QUESTIONS:
        tid = httpx.post(f"{B}/query", json={"question": q}).json()["task_id"]
        while (s := httpx.get(f"{B}/status/{tid}").json())["status"] not in ("success", "failure"):
            time.sleep(3)
        out.append(s["result"] if s["status"] == "success" else s)
for r in out:
    print("TOOLS:", r.get("tools_used"))
    print(json.dumps({k: r.get(k) for k in ("question", "answer", "supporting_chunks", "confidence", "uncertainty")}, indent=2))
os.makedirs("outputs", exist_ok=True)
json.dump(out, open("outputs/answers.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
