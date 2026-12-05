"""
De-risk the Azure Document Intelligence Free (F0) tier BEFORE spending a full
run on the 123-page book: historically, F0 has capped page count per single
analyze call for some prebuilt models (separate from the 500-pages/month
ceiling). This slices out the first few pages, runs extract_pdf on just
that slice, and reports what actually came back -- cheap to re-run, cheap
on quota, and tells us immediately whether we need to batch full-book calls.

Usage:
    python scripts/test_ocr_sample.py "Principles of Public Health.pdf" 5
"""

from __future__ import annotations

import os
import sys

from dotenv import load_dotenv
from pypdf import PdfReader, PdfWriter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
load_dotenv()

from app.ocr import extract_pdf  # noqa: E402


def make_sample_pdf(source_path: str, n_pages: int, out_path: str) -> str:
    reader = PdfReader(source_path)
    writer = PdfWriter()
    total = len(reader.pages)
    for i in range(min(n_pages, total)):
        writer.add_page(reader.pages[i])
    with open(out_path, "wb") as f:
        writer.write(f)
    print(f"Sample PDF: {min(n_pages, total)} of {total} source pages -> {out_path}")
    return out_path


def main() -> None:
    source_path = sys.argv[1] if len(sys.argv) > 1 else "Principles of Public Health.pdf"
    n_pages = int(sys.argv[2]) if len(sys.argv) > 2 else 5

    sample_path = make_sample_pdf(source_path, n_pages, "outputs/_ocr_sample.pdf")
    paragraphs = extract_pdf(sample_path)

    pages_seen = sorted({p.page for p in paragraphs if p.page is not None})
    print(f"\nRequested {n_pages} pages, got paragraphs spanning pages: {pages_seen}")
    if pages_seen and max(pages_seen) < n_pages:
        print(
            f"⚠️  Only {max(pages_seen)} page(s) came back out of {n_pages} requested "
            "-- the tier may be capping pages per call. Check the Azure portal quota "
            "page and consider batching full-book calls in chunks of "
            f"{max(pages_seen)} pages with page-number offsetting."
        )
    else:
        print("✅ Full requested page range came back. No per-call page cap observed.")

    print(f"\n{len(paragraphs)} body paragraphs extracted. First 3:")
    for p in paragraphs[:3]:
        print(f"  [p{p.page}] chapter={p.chapter!r} section={p.section!r}")
        print(f"    {p.text[:120]}")


if __name__ == "__main__":
    main()
