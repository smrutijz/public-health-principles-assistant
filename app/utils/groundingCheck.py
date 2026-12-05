"""Independent faithfulness check (LLM-as-judge) of a finished answer against its cited chunks.

Splits the answer into sentences and marks each supported / unsupported by the evidence ONLY.
Feeds: final `confidence` (= model confidence x faithfulness), `unsupported_claims`, and per-sentence
`sentences` flags the UI can use for uncertainty highlighting.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class SentenceCheck(BaseModel):
    text: str = Field(description="One sentence of the answer, verbatim.")
    supported: bool = Field(description="True only if the evidence chunks directly support it.")


class GroundingReport(BaseModel):
    sentences: list[SentenceCheck]


def check_grounding(llm, answer: str, evidence: list[dict], callbacks=None) -> dict:
    if not evidence:
        return {"faithfulness": 0.0, "sentences": [], "unsupported_claims": []}
    ctx = "\n\n".join(f"[{e['chunk_id']}] {e['text']}" for e in evidence)
    prompt = ("You are a strict fact-checker. Using ONLY the evidence, split the ANSWER into sentences and mark "
              "each as supported (the evidence states or directly implies it) or not.\n\n"
              f"EVIDENCE:\n{ctx}\n\nANSWER:\n{answer}")
    report = llm.with_structured_output(GroundingReport).invoke(prompt, config={"callbacks": callbacks or []})
    sents = [s.model_dump() for s in report.sentences]
    ok = sum(s["supported"] for s in sents)
    return {
        "faithfulness": round(ok / len(sents), 2) if sents else 0.0,
        "sentences": sents,
        "unsupported_claims": [s["text"] for s in sents if not s["supported"]],
    }
