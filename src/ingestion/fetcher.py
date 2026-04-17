# ============================================
# ArXiv Fetcher — Download PDFs + Extract Metadata
# ============================================

import asyncio
import logging
import re
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

from src.config import get_settings
from src.exceptions import ArxivFetchError, ArxivRateLimitError, InvalidArxivIdError

logger = logging.getLogger(__name__)

# ArXiv ID pattern: YYMM.NNNNN with optional version suffix
ARXIV_ID_PATTERN = re.compile(r"^\d{4}\.\d{4,5}(v\d+)?$")

# ArXiv rate limit: max 1 request per 3 seconds
ARXIV_RATE_LIMIT_DELAY = 3.0


class PaperMetadata(BaseModel):
    """Metadata extracted from ArXiv API for a paper."""

    arxiv_id: str
    title: str
    authors: list[str] = Field(default_factory=list)
    abstract: str = ""
    categories: list[str] = Field(default_factory=list)
    published_date: str = ""
    pdf_url: str = ""


def validate_arxiv_id(arxiv_id: str) -> str:
    """Validate and normalize an ArXiv paper ID.

    Args:
        arxiv_id: The ArXiv paper ID to validate.

    Returns:
        Normalized arxiv_id (without version suffix).

    Raises:
        InvalidArxivIdError: If the ID format is invalid.
    """
    arxiv_id = arxiv_id.strip()
    if not ARXIV_ID_PATTERN.match(arxiv_id):
        raise InvalidArxivIdError(
            message=f"Invalid ArXiv ID format: '{arxiv_id}'",
            detail="Expected format: YYMM.NNNNN (e.g. 1706.03762)",
        )
    # Strip version suffix for consistency
    base_id = re.sub(r"v\d+$", "", arxiv_id)
    return base_id


async def fetch_paper_metadata(arxiv_id: str) -> PaperMetadata:
    """Fetch paper metadata from the ArXiv Atom API.

    Args:
        arxiv_id: Validated ArXiv paper ID.

    Returns:
        PaperMetadata with title, authors, abstract, categories, etc.

    Raises:
        ArxivFetchError: If the API request fails or paper is not found.
        ArxivRateLimitError: If rate limited by ArXiv.
    """
    api_url = f"http://export.arxiv.org/api/query?id_list={arxiv_id}"
    logger.info(f"Fetching metadata from ArXiv API: {arxiv_id}")

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        try:
            response = await client.get(api_url)
        except httpx.TimeoutException:
            raise ArxivFetchError(
                message=f"Timeout fetching metadata for {arxiv_id}",
                detail="ArXiv API did not respond within 30 seconds",
            )
        except httpx.RequestError as e:
            raise ArxivFetchError(
                message=f"Network error fetching metadata for {arxiv_id}",
                detail=str(e),
            )

        if response.status_code == 429:
            raise ArxivRateLimitError(
                message="ArXiv API rate limit exceeded",
                detail="Wait at least 3 seconds between requests",
            )

        if response.status_code != 200:
            raise ArxivFetchError(
                message=f"ArXiv API returned status {response.status_code}",
                detail=response.text[:500],
            )

    return _parse_atom_response(arxiv_id, response.text)


def _parse_atom_response(arxiv_id: str, xml_text: str) -> PaperMetadata:
    """Parse ArXiv Atom XML response into PaperMetadata.

    Args:
        arxiv_id: The requested ArXiv ID.
        xml_text: Raw XML response from ArXiv API.

    Returns:
        Parsed PaperMetadata.

    Raises:
        ArxivFetchError: If the paper is not found in the response.
    """
    import xml.etree.ElementTree as ET

    ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise ArxivFetchError(
            message=f"Failed to parse ArXiv API response for {arxiv_id}",
            detail=str(e),
        )

    entries = root.findall("atom:entry", ns)
    if not entries:
        raise ArxivFetchError(
            message=f"Paper {arxiv_id} not found on ArXiv",
            detail="No entries returned from ArXiv API",
        )

    entry = entries[0]

    # Check for ArXiv error response (paper not found returns an entry with id but no title)
    title_elem = entry.find("atom:title", ns)
    title = title_elem.text.strip().replace("\n", " ") if title_elem is not None and title_elem.text else ""

    if not title or title.lower().startswith("error"):
        raise ArxivFetchError(
            message=f"Paper {arxiv_id} not found on ArXiv",
            detail="ArXiv returned an error entry",
        )

    # Authors
    authors = []
    for author_elem in entry.findall("atom:author", ns):
        name_elem = author_elem.find("atom:name", ns)
        if name_elem is not None and name_elem.text:
            authors.append(name_elem.text.strip())

    # Abstract
    summary_elem = entry.find("atom:summary", ns)
    abstract = summary_elem.text.strip().replace("\n", " ") if summary_elem is not None and summary_elem.text else ""

    # Published date
    published_elem = entry.find("atom:published", ns)
    published_date = ""
    if published_elem is not None and published_elem.text:
        published_date = published_elem.text.strip()[:10]  # YYYY-MM-DD

    # Categories
    categories = []
    for cat_elem in entry.findall("atom:category", ns):
        term = cat_elem.get("term")
        if term:
            categories.append(term)

    # Also check arxiv:primary_category
    primary_cat = entry.find("arxiv:primary_category", ns)
    if primary_cat is not None:
        term = primary_cat.get("term")
        if term and term not in categories:
            categories.insert(0, term)

    # PDF URL
    pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"

    return PaperMetadata(
        arxiv_id=arxiv_id,
        title=title,
        authors=authors,
        abstract=abstract,
        categories=categories,
        published_date=published_date,
        pdf_url=pdf_url,
    )


async def download_pdf(arxiv_id: str, pdf_url: str | None = None) -> Path:
    """Download a paper's PDF from ArXiv.

    Args:
        arxiv_id: The ArXiv paper ID.
        pdf_url: Optional custom PDF URL. Defaults to ArXiv PDF endpoint.

    Returns:
        Path to the downloaded PDF file.

    Raises:
        ArxivFetchError: If the download fails.
    """
    settings = get_settings()
    pdf_dir = Path(settings.data.pdfs_dir)
    pdf_dir.mkdir(parents=True, exist_ok=True)

    pdf_path = pdf_dir / f"{arxiv_id}.pdf"

    # Idempotent: skip if already downloaded and non-empty
    if pdf_path.exists() and pdf_path.stat().st_size > 0:
        logger.info(f"PDF already exists: {pdf_path}")
        return pdf_path

    url = pdf_url or f"https://arxiv.org/pdf/{arxiv_id}.pdf"
    logger.info(f"Downloading PDF: {url}")

    # Respect ArXiv rate limit
    await asyncio.sleep(ARXIV_RATE_LIMIT_DELAY)

    async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
        try:
            response = await client.get(url)
        except httpx.TimeoutException:
            raise ArxivFetchError(
                message=f"Timeout downloading PDF for {arxiv_id}",
                detail="ArXiv PDF server did not respond within 120 seconds",
            )
        except httpx.RequestError as e:
            raise ArxivFetchError(
                message=f"Network error downloading PDF for {arxiv_id}",
                detail=str(e),
            )

        if response.status_code != 200:
            raise ArxivFetchError(
                message=f"Failed to download PDF for {arxiv_id}: HTTP {response.status_code}",
                detail=response.text[:500],
            )

        # Verify we got a PDF (not an HTML error page)
        content_type = response.headers.get("content-type", "")
        if "pdf" not in content_type and not response.content[:5] == b"%PDF-":
            raise ArxivFetchError(
                message=f"Downloaded content is not a PDF for {arxiv_id}",
                detail=f"Content-Type: {content_type}",
            )

        pdf_path.write_bytes(response.content)
        logger.info(f"PDF saved: {pdf_path} ({len(response.content)} bytes)")

    return pdf_path


async def fetch_and_download(arxiv_id: str) -> tuple[PaperMetadata, Path]:
    """Fetch metadata and download PDF for an ArXiv paper.

    This is the main entry point for the fetcher. It validates the ID,
    fetches metadata, and downloads the PDF.

    Args:
        arxiv_id: Raw ArXiv paper ID (will be validated).

    Returns:
        Tuple of (PaperMetadata, Path to PDF).

    Raises:
        InvalidArxivIdError: If the ID format is invalid.
        ArxivFetchError: If fetching metadata or PDF fails.
    """
    validated_id = validate_arxiv_id(arxiv_id)
    metadata = await fetch_paper_metadata(validated_id)
    pdf_path = await download_pdf(validated_id, metadata.pdf_url)
    return metadata, pdf_path
