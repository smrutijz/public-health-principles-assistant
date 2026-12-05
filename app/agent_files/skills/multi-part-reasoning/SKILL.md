---
name: multi-part-reasoning
description: Use for "explain why A and B together beat either alone", comparisons, or any question that needs evidence from several parts of the book.
---

# Multi-part / synthesis questions

1. Split the question into 2-3 sub-questions (e.g. "how does the book say germs are kept out of the body?",
   "how does it say a clean environment limits germs?", "what does it say about combining them?").
2. Delegate each sub-question to the `evidence-researcher` subagent via the task tool (run them in parallel).
   Each returns chunk_ids with short quotes.
3. Synthesize: state each measure, then the book's reason they reinforce one another.
   Only claim the "together is better" link if a chunk supports it; otherwise say the book implies it and lower confidence.
4. `submit_answer` with chunk_ids from ALL sub-questions.
