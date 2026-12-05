"""
Chunking: merge consecutive OCR paragraphs that share a chapter/section into
chunks of ~TARGET_TOKENS, never crossing a heading boundary. Each chunk keeps
its page range and structure so answers can cite chunk_id + page.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import tiktoken

from app.utils.adiExtractor import Paragraph

TARGET_TOKENS = 450
MAX_TOKENS = 700

_enc = tiktoken.get_encoding("cl100k_base")


def _tokens(text: str) -> int:
    return len(_enc.encode(text))


@dataclass
class Chunk:
    chunk_id: str
    content: str
    page_start: int | None
    page_end: int | None
    chapter: str | None
    section: str | None


def _slug(text: str | None, limit: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")
    return s[:limit].strip("_") or "x"


def _split_long(text: str) -> list[str]:
    """Split an oversized paragraph on sentence boundaries."""
    parts, buf = [], ""
    for sent in re.split(r"(?<=[.!?])\s+", text):
        if buf and _tokens(buf + " " + sent) > MAX_TOKENS:
            parts.append(buf)
            buf = sent
        else:
            buf = f"{buf} {sent}".strip()
    if buf:
        parts.append(buf)
    return parts


def chunk_paragraphs(paragraphs: list[Paragraph]) -> list[Chunk]:
    chunks: list[Chunk] = []
    counters: dict[str, int] = {}

    buf: list[str] = []
    buf_tokens = 0
    pages: list[int] = []
    ctx: tuple[str | None, str | None] = (None, None)

    def flush() -> None:
        nonlocal buf, buf_tokens, pages
        if not buf:
            return
        if ctx == (None, None):   # no heading known -> use the page so the id stays meaningful
            prefix = f"p{min(pages)}" if pages else "x"
        else:
            prefix = "_".join(_slug(x) for x in ctx if x)   # skip an empty chapter/section
        n = counters.get(prefix, 0) + 1   # keyed by slug so truncated names can't collide
        counters[prefix] = n
        chunks.append(Chunk(
            chunk_id=f"{prefix}_{n:02d}",
            content="\n".join(buf),
            page_start=min(pages) if pages else None,
            page_end=max(pages) if pages else None,
            chapter=ctx[0],
            section=ctx[1],
        ))
        buf, buf_tokens, pages = [], 0, []

    for p in paragraphs:
        key = (p.chapter, p.section)
        if key != ctx:          # heading boundary -> close current chunk
            flush()
            ctx = key
        for piece in (_split_long(p.text) if _tokens(p.text) > MAX_TOKENS else [p.text]):
            t = _tokens(piece)
            if buf and buf_tokens + t > TARGET_TOKENS:
                flush()
            buf.append(piece)
            buf_tokens += t
            if p.page is not None:
                pages.append(p.page)
    flush()
    return chunks
