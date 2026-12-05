---
name: book-qa
description: Answer a single factual or descriptive question about the book using search_book, then submit a grounded, cited answer.
---

# Book Q&A workflow

1. Call `search_book` with the question (or its key phrase). Read ALL returned chunks.
2. If the top chunks do not cover the question, rephrase with the book's vocabulary and search again (max 3 searches).
3. Pick the 2-5 chunks that directly support the answer. Drop chunks that are merely related.
4. Write the answer using only those chunks. Prefer the book's wording; no outside facts.
5. `submit_answer(answer, chunk_ids, confidence, uncertainty)`.

Confidence guide: 0.9+ the book states it directly; 0.6-0.8 stitched from several chunks;
below 0.5 evidence is thin or off-topic -- say so in `uncertainty`.
If nothing relevant exists, submit an answer saying the book does not cover it, with empty chunk_ids and confidence <= 0.2.
