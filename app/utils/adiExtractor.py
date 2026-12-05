"""
OCR extraction via Azure Document Intelligence (prebuilt-layout model).

Why prebuilt-layout (not prebuilt-read): it returns paragraphs tagged with a
semantic `role` (title, sectionHeading, pageHeader, pageFooter, pageNumber,
footnote, or None for body text) plus a page number per paragraph. That lets
us drop running headers/footers and recover chapter/section structure
without any custom regex or LLM cleanup pass.

Env vars / client construction mirror extraction-deepagent's
app/utils/adiExtractor.py (DOCUMENTINTELLIGENCE_ENDPOINT/_API_KEY,
AnalyzeDocumentRequest(bytes_source=...)) for consistency across projects.

KNOWN RISK TO VERIFY FIRST: the Free (F0) tier has historically capped
page count per single analyze call for some prebuilt models (older
Form Recognizer F0 capped "Read" at 2 pages/request, separate from the
500-pages/month ceiling). Run `scripts/test_ocr_sample.py` against just
the first few pages before burning the full 123-page book through this.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass

from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import AnalyzeDocumentRequest, AnalyzeResult
from azure.core.credentials import AzureKeyCredential
from dotenv import load_dotenv
from pypdf import PdfReader

load_dotenv()

# Roles that are noise for this task -- drop them from the extracted text.
NOISE_ROLES = {"pageHeader", "pageFooter", "pageNumber"}
# Roles that mark structural boundaries (used to tag chunks with chapter/section).
HEADING_ROLES = {"title", "sectionHeading"}

# Global page/call counter -- Free (F0) tier has a 500-pages/month ceiling,
# so every analyze call's page count is tracked here to watch quota usage
# across a session (same pattern as adiExtractor.py's adi_counter).
_adi_lock = threading.Lock()
adi_counter = {"pages": 0, "calls": 0}


def _accumulate_adi(result: AnalyzeResult) -> None:
    pages = len(result.pages) if result.pages else 0
    with _adi_lock:
        adi_counter["pages"] += pages
        adi_counter["calls"] += 1


@dataclass
class Paragraph:
    text: str
    page: int
    role: str | None       # None == body text
    chapter: str | None    # most recent HEADING_ROLES text seen so far
    section: str | None    # most recent sectionHeading seen so far (if title != section)


def _client() -> DocumentIntelligenceClient:
    endpoint = os.environ["DOCUMENTINTELLIGENCE_ENDPOINT"]
    key = os.environ["DOCUMENTINTELLIGENCE_API_KEY"]
    return DocumentIntelligenceClient(endpoint=endpoint, credential=AzureKeyCredential(key))


def extract_pdf(pdf_path: str) -> list[Paragraph]:
    """
    Run ADI prebuilt-layout over the full PDF and return an ordered list of
    Paragraph records with noise roles already filtered out and chapter/
    section context attached.
    """
    client = _client()

    with open(pdf_path, "rb") as f:
        file_bytes = f.read()

    poller = client.begin_analyze_document(
        "prebuilt-layout",
        AnalyzeDocumentRequest(bytes_source=file_bytes),
    )
    result: AnalyzeResult = poller.result()
    _accumulate_adi(result)

    # Fail loudly on a partial result (e.g. a Free-tier per-call page cap)
    # instead of silently ingesting a truncated book.
    expected = len(PdfReader(pdf_path).pages)
    got = len(result.pages) if result.pages else 0
    if got < expected:
        raise RuntimeError(
            f"ADI returned {got} of {expected} pages -- the tier may cap pages per call. "
            "Refusing to ingest a partial document."
        )

    paragraphs: list[Paragraph] = []
    current_chapter: str | None = None
    current_section: str | None = None

    for p in result.paragraphs:
        role = p.role  # None for plain body text
        page = p.bounding_regions[0].page_number if p.bounding_regions else None

        if role == "title":
            current_chapter = p.content
            current_section = None
            continue  # headings aren't retrieval content themselves
        if role == "sectionHeading":
            current_section = p.content
            continue
        if role in NOISE_ROLES:
            continue
        # role is None (body text) or "footnote" -- keep as content
        paragraphs.append(
            Paragraph(
                text=p.content,
                page=page,
                role=role,
                chapter=current_chapter,
                section=current_section,
            )
        )

    return paragraphs


if __name__ == "__main__":
    import json
    import sys

    pdf_path = sys.argv[1] if len(sys.argv) > 1 else "Principles of Public Health.pdf"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "outputs/ocr_paragraphs.json"

    paras = extract_pdf(pdf_path)
    print(f"Extracted {len(paras)} body paragraphs across "
          f"{max((p.page for p in paras if p.page), default=0)} pages.")
    print(f"ADI usage this run: {adi_counter['pages']} pages / {adi_counter['calls']} call(s).")

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump([p.__dict__ for p in paras], f, ensure_ascii=False, indent=2)
    print(f"Wrote {out_path}")
