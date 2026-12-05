"""Score the live agent on approved golden examples (eval/golden_examples.json). Used by dev_skills/improve-agent.
Run: uv run python scripts/eval_golden.py            -> prints per-example PASS/FAIL, writes outputs/eval_report.json
Checks: must_mention_any_of (every group needs one keyword), citations present, faithfulness >= 0.6,
and out-of-book questions must be refused with no citations."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.services.harness import answer_question

examples = [e for e in json.load(open("eval/golden_examples.json", encoding="utf-8")) if e.get("approved")]
report = []
for e in examples:
    r = answer_question(e["question"])
    text = r["answer"].lower()
    if e.get("expect_refusal"):
        ok, why = (not r["supporting_chunks"]), "must refuse with no citations"
    else:
        missing = [g for g in e["must_mention_any_of"] if not any(k in text for k in g)]
        ok = not missing and bool(r["supporting_chunks"]) and r.get("faithfulness", 0) >= 0.6
        why = f"missing={missing} cites={len(r['supporting_chunks'])} faithfulness={r.get('faithfulness')}"
    print(("PASS" if ok else "FAIL"), e["id"], why)
    report.append({"id": e["id"], "pass": ok, "why": why, "answer": r["answer"], "confidence": r.get("confidence")})
json.dump(report, open("outputs/eval_report.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print(f"{sum(x['pass'] for x in report)}/{len(report)} passed")
