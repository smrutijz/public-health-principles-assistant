"""
OCR extraction via Azure Document Intelligence (prebuilt-layout).

Why prebuilt-layout (not prebuilt-read): paragraphs come back tagged with a
semantic `role` (title, sectionHeading, pageHeader, pageFooter, pageNumber,
footnote, or None for body text) plus a page number, so running headers/
footers are dropped and chapter/section structure is recovered without regex
or an LLM cleanup pass.

The PDF is OCR'd in small BATCHES of pages (ADI_BATCH_PAGES, default 2):
  * the Free (F0) tier caps pages/size per request, so one whole-book call fails;
  * each batch result is cached (app/utils/ocrCache.py: Azure Blob or local disk, keyed by file hash),
    so a failed run resumes where it stopped and never re-pays for pages.

Client construction mirrors extraction-deepagent's app/utils/adiExtractor.py.
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import threading
from dataclasses import dataclass

from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import AnalyzeDocumentRequest, AnalyzeResult
from azure.core.credentials import AzureKeyCredential
from dotenv import load_dotenv
from pypdf import PdfReader, PdfWriter
from app.core.cancel import IngestCancelled
from app.utils.ocrCache import get_cache
from tenacity import retry, stop_after_attempt, wait_exponential

load_dotenv()
logger = logging.getLogger("adi")

BATCH_PAGES = int(os.getenv("ADI_BATCH_PAGES", "").strip() or "2")

# Roles that are noise -- dropped from the extracted text.
NOISE_ROLES = {"pageHeader", "pageFooter", "pageNumber"}

# Book-specific cleanups (Project Gutenberg editions): "[Pg 12]" / "[vi]" page
# markers, and the printed Contents page (a list of titles, not content).
_PAGE_MARK = re.compile(r"\[\s*(?:pg|page)\.?\s*\w+\s*\]|\[[ivxlcdm]+\]", re.I)
_CONTENTS_HEADING = re.compile(r"^\s*(table of\s+)?contents\b", re.I)
_INDEX_HEADING = re.compile(r"^\s*index\s*$", re.I)            # back-of-book index
# Headings that open a new chapter even when ADI tags them sectionHeading.
_CHAPTER_START = re.compile(r"^\s*(chapter|appendix)\b", re.I)
_BARE_CHAPTER = re.compile(r"^\s*chapter[\s_]+[ivxlc\d]+\.?\s*$", re.I)   # number only, title follows

# Global page/call counter -- Free (F0) tier has a 500-pages/month ceiling.
_adi_lock = threading.Lock()
adi_counter = {"pages": 0, "calls": 0}


class InvalidDocumentError(ValueError):
    """The file is unusable (not a PDF, no pages, or no extractable text)."""


@dataclass
class Paragraph:
    text: str
    page: int | None
    role: str | None       # None == body text
    chapter: str | None    # most recent title seen so far
    section: str | None    # most recent sectionHeading since that title


def _accumulate_adi(result: AnalyzeResult) -> None:
    pages = len(result.pages) if result.pages else 0
    with _adi_lock:
        adi_counter["pages"] += pages
        adi_counter["calls"] += 1


def _client() -> DocumentIntelligenceClient:
    endpoint = os.environ["DOCUMENTINTELLIGENCE_ENDPOINT"]
    key = os.environ["DOCUMENTINTELLIGENCE_API_KEY"]
    return DocumentIntelligenceClient(endpoint=endpoint, credential=AzureKeyCredential(key))


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=20), reraise=True)
def _analyze(client: DocumentIntelligenceClient, data: bytes) -> AnalyzeResult:
    poller = client.begin_analyze_document("prebuilt-layout", AnalyzeDocumentRequest(bytes_source=data))
    result = poller.result()
    _accumulate_adi(result)
    return result


def _ocr_batch(client, reader: PdfReader, start: int, end: int, sha256: str) -> list[dict]:
    """OCR pages [start, end) (0-based). Returns raw paragraph records, cached on disk."""
    cache, cache_key = get_cache(), f"{sha256}_b{BATCH_PAGES}_{start}"
    cached = cache.get(cache_key)
    if cached is not None:
        logger.info("OCR pages %d-%d: cache hit", start + 1, end)
        return json.loads(cached)

    writer = PdfWriter()
    for i in range(start, end):
        writer.add_page(reader.pages[i])
    buf = io.BytesIO()
    writer.write(buf)

    result = _analyze(client, buf.getvalue())
    got, expected = len(result.pages or []), end - start
    if got < expected:
        raise RuntimeError(f"ADI returned {got} of {expected} pages for pages {start + 1}-{end}; "
                           "refusing to ingest a partial document.")

    records = [
        {
            "text": p.content,
            # ADI numbers pages within the batch (1-based); shift to the real page.
            "page": start + p.bounding_regions[0].page_number if p.bounding_regions else None,
            "role": p.role,
        }
        for p in (result.paragraphs or [])
    ]
    cache.put(cache_key, json.dumps(records, ensure_ascii=False))
    logger.info("OCR pages %d-%d: done (%d paragraphs)", start + 1, end, len(records))
    return records


def _build_paragraphs(records: list[dict], total_pages: int) -> list[Paragraph]:
    """Drop noise, track chapter/section, return ordered body paragraphs."""
    # Pages carrying a "Contents" heading hold a list of titles, not content.
    contents_pages = {
        r["page"] for r in records
        if r["role"] in ("title", "sectionHeading") and _CONTENTS_HEADING.match(r["text"])
    }

    # Everything from the "INDEX" heading onward is a page-number list.
    index_start = min(
        (r["page"] for r in records
         if r["role"] in ("title", "sectionHeading") and _INDEX_HEADING.match(r["text"])),
        default=None,
    )

    paragraphs: list[Paragraph] = []
    chapter: str | None = None
    section: str | None = None

    for r in records:
        role, page = r["role"], r["page"]
        if role in NOISE_ROLES or page in contents_pages:
            continue
        if index_start is not None and page is not None and page >= index_start:
            continue
        if role in ("title", "sectionHeading"):
            text = r["text"].replace("_", " ").strip()
            if chapter and _BARE_CHAPTER.match(chapter) and section is None:
                chapter = f"{chapter} {text}"          # "CHAPTER XI" + its title line
            elif role == "title" or _CHAPTER_START.match(text):
                chapter, section = text, None
            else:
                section = text
            continue
        text = _PAGE_MARK.sub("", r["text"]).strip()
        if text:
            paragraphs.append(Paragraph(text=text, page=page, role=role, chapter=chapter, section=section))

    if not paragraphs:
        raise InvalidDocumentError("No extractable text found in the document.")
    pages_with_text = len({p.page for p in paragraphs})
    if pages_with_text < total_pages * 0.5:
        logger.warning("Only %d of %d pages produced body text -- check the OCR output.",
                       pages_with_text, total_pages)
    return paragraphs


def open_pdf(path: str) -> PdfReader:
    """Open a PDF, or raise InvalidDocumentError (corrupt, empty, or password-protected)."""
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):   # many PDFs are owner-locked only
            raise InvalidDocumentError("The PDF is password-protected.")
        if len(reader.pages) == 0:
            raise InvalidDocumentError("The PDF has no pages.")
        return reader
    except InvalidDocumentError:
        raise
    except Exception:
        raise InvalidDocumentError("The file is not a valid PDF.")


def extract_pdf(pdf_path: str, sha256: str, cancel_check=None) -> list[Paragraph]:
    """OCR a PDF in batches (resumable via the cache) and return body paragraphs.
    cancel_check: optional callable; if it returns True between batches we stop."""
    reader = open_pdf(pdf_path)
    total = len(reader.pages)
    client = _client()

    records: list[dict] = []
    for start in range(0, total, BATCH_PAGES):
        if cancel_check and cancel_check():
            raise IngestCancelled()
        records += _ocr_batch(client, reader, start, min(start + BATCH_PAGES, total), sha256)
    return _build_paragraphs(records, total)
