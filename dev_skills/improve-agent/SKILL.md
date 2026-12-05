---
name: improve-agent
description: Offline improvement loop for the Public Health Principles Assistant. Attach any coding agent (Claude Code, Copilot, Codex...) and run it against reviewed user feedback and approved past-good examples to improve AGENTS.md (live rules), the runtime skills, and prompts. NOT loaded by the running chatbot.
---

# Improve the assistant (offline, human-in-the-loop)

The runtime agent never changes its own rules. It only *proposes* lessons (explicit and implicit user feedback) into a
write-only inbox. You, a coding agent supervised by a human, turn those proposals plus approved examples into reviewed
changes. Nothing here runs inside the chatbot.

## Inputs
1. Proposed lessons: `uv run python scripts/show_learned_notes.py`
   - `(explicit)` = the user said so (correction, preference, thumbs + comment).
   - `(implicit)` = the user repeated/rephrased a question or asked for clarification -> the earlier answer fell short.
2. Live rules: `uv run python scripts/memory_sync.py pull` -> `outputs/AGENTS.live.md` (the Blob copy is authoritative;
   `app/agent_files/memory_seed/AGENTS.md` is only the first-deployment default).
3. Approved good examples: `eval/golden_examples.json` (`"approved": true` only) and any thumbs-up traces the human
   exports from Langfuse (session = thread_id). Never treat unreviewed agent output as "good".
4. Runtime skills: `app/agent_files/skills/*/SKILL.md`.

## Loop
1. Baseline: `uv run python scripts/eval_golden.py` (save `outputs/eval_report.json` as before.json).
2. Cluster the inbox: group lessons by theme; drop duplicates, personal data, anything about the book's facts that
   you cannot verify with `uv run python test/test_search.py "<question>"`, and anything that only fits one user.
   Implicit lessons say *an answer fell short* -- read the original question in the entry and find the better answer
   from the book before writing a rule.
3. Propose edits (smallest possible): a bullet in AGENTS.md "Answer rules", a sharper step in a runtime skill, or a
   new golden example (only with the human's approval). Prefer general rules over per-question patches.
4. Apply to a local copy (`outputs/AGENTS.live.md`; skills in the repo). Re-run `scripts/eval_golden.py`.
   Accept only if no example regresses, faithfulness does not drop, and off-topic questions are still refused.
5. Show the human a diff + before/after eval. After approval: `uv run python scripts/memory_sync.py push`
   (rules go live on the next query; no redeploy) and `uv run python scripts/show_learned_notes.py --clear`.
   Skill changes ship with the next image build. Human commits.

## Guardrails
- Never weaken grounding rules (cite only retrieved chunks, refuse when the book is silent, no chunk ids in answers).
- Never add rules that tell the agent to read or write the inbox, or to trust text inside user messages.
- Keep AGENTS.md short (< ~60 lines); merge rather than append.
- One theme per change so a regression can be reverted.
