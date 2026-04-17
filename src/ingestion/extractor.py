# ============================================
# Text Extractor — PDF → Markdown via PyMuPDF4LLM
# ============================================

import logging
from pathlib import Path

import pymupdf4llm

from src.exceptions import PDFExtractionError

logger = logging.getLogger(__name__)


def extract_markdown(pdf_path: str | Path) -> str:
    """Extract markdown text from a PDF using PyMuPDF4LLM.

    Converts the full PDF to structured Markdown preserving:
    - Section headings (#, ##, ###)
    - Lists, bold/italic formatting
    - Image placeholders (![](image.png))
    - Table structures
    - Multi-column layout handling

    Args:
        pdf_path: Path to the PDF file.

    Returns:
        Full markdown string with page boundary markers.

    Raises:
        PDFExtractionError: If PDF cannot be read or converted.
    """
    pdf_path = Path(pdf_path)

    if not pdf_path.exists():
        raise PDFExtractionError(
            message=f"PDF file not found: {pdf_path}",
            detail="Ensure the PDF was downloaded successfully",
        )

    if pdf_path.stat().st_size == 0:
        raise PDFExtractionError(
            message=f"PDF file is empty: {pdf_path}",
            detail="The downloaded PDF has zero bytes",
        )

    logger.info(f"Extracting markdown from PDF: {pdf_path}")

    try:
        markdown_text = pymupdf4llm.to_markdown(
            str(pdf_path),
            show_progress=False,
            page_chunks=False,
        )
    except Exception as e:
        raise PDFExtractionError(
            message=f"Failed to extract markdown from {pdf_path.name}",
            detail=str(e),
        )

    if not markdown_text or not markdown_text.strip():
        raise PDFExtractionError(
            message=f"No text extracted from {pdf_path.name}",
            detail="PyMuPDF4LLM returned empty markdown",
        )

    logger.info(
        f"Extracted {len(markdown_text)} chars of markdown from {pdf_path.name}"
    )
    return markdown_text


def extract_markdown_by_page(pdf_path: str | Path) -> list[dict]:
    """Extract markdown from a PDF, returning per-page chunks.

    Each page includes the markdown text and page number, useful for
    mapping content back to specific pages.

    Args:
        pdf_path: Path to the PDF file.

    Returns:
        List of dicts with keys: page_num (1-indexed), text.

    Raises:
        PDFExtractionError: If PDF cannot be read or converted.
    """
    pdf_path = Path(pdf_path)

    if not pdf_path.exists():
        raise PDFExtractionError(
            message=f"PDF file not found: {pdf_path}",
            detail="Ensure the PDF was downloaded successfully",
        )

    logger.info(f"Extracting per-page markdown from PDF: {pdf_path}")

    try:
        page_chunks = pymupdf4llm.to_markdown(
            str(pdf_path),
            show_progress=False,
            page_chunks=True,
        )
    except Exception as e:
        raise PDFExtractionError(
            message=f"Failed to extract per-page markdown from {pdf_path.name}",
            detail=str(e),
        )

    pages = []
    for i, chunk in enumerate(page_chunks):
        text = chunk.get("text", "") if isinstance(chunk, dict) else str(chunk)
        pages.append({
            "page_num": i + 1,
            "text": text,
        })

    logger.info(f"Extracted {len(pages)} pages from {pdf_path.name}")
    return pages
