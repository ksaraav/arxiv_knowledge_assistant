# ============================================
# Section-Aware Chunker — Markdown → Chunks
# Respects document structure (headings, sections)
# ============================================

import logging
import re

import tiktoken
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# Default chunking parameters
DEFAULT_CHUNK_SIZE = 800     # target tokens per chunk
DEFAULT_CHUNK_OVERLAP = 100  # overlap tokens between chunks
MIN_CHUNK_SIZE = 50          # minimum tokens for a chunk to be kept
MAX_CHUNK_SIZE = 1200        # absolute max tokens per chunk

# Heading patterns for section detection
HEADING_PATTERN = re.compile(r"^(#{1,4})\s+(.+)$", re.MULTILINE)

# Abstract detection
ABSTRACT_PATTERNS = [
    re.compile(r"^#{1,3}\s*Abstract\s*$", re.MULTILINE | re.IGNORECASE),
    re.compile(r"^\*\*Abstract\*\*", re.MULTILINE | re.IGNORECASE),
]

# Reference section detection (to skip)
REFERENCE_PATTERNS = [
    re.compile(r"^#{1,3}\s*References?\s*$", re.MULTILINE | re.IGNORECASE),
    re.compile(r"^#{1,3}\s*Bibliography\s*$", re.MULTILINE | re.IGNORECASE),
]


class ChunkData(BaseModel):
    """A single text chunk with metadata."""

    chunk_index: int
    chunk_text: str
    chunk_type: str = "text"  # abstract, text, table, figure
    section_title: str = ""
    page_num: int | None = None
    token_count: int = 0
    metadata: dict = Field(default_factory=dict)


def _get_tokenizer() -> tiktoken.Encoding:
    """Get tiktoken encoder for token counting.

    Returns:
        tiktoken Encoding instance (cl100k_base).
    """
    return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    """Count tokens in text using tiktoken.

    Args:
        text: The text to count tokens for.

    Returns:
        Number of tokens.
    """
    enc = _get_tokenizer()
    return len(enc.encode(text))


def chunk_markdown(
    markdown: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
    skip_references: bool = True,
) -> list[ChunkData]:
    """Split markdown into section-aware chunks.

    Chunking strategy:
    1. Parse markdown into sections by headings
    2. Abstract gets its own chunk (chunk_type="abstract")
    3. Reference sections are skipped
    4. Each section is split into chunks of chunk_size tokens
    5. Consecutive chunks have chunk_overlap tokens of overlap
    6. Standalone tables get chunk_type="table"

    Args:
        markdown: The enriched markdown text.
        chunk_size: Target tokens per chunk (default 800).
        chunk_overlap: Overlap tokens between chunks (default 100).
        skip_references: Whether to skip reference sections (default True).

    Returns:
        List of ChunkData objects ordered by chunk_index.
    """
    if not markdown or not markdown.strip():
        logger.warning("Empty markdown, returning no chunks")
        return []

    sections = _split_into_sections(markdown)
    logger.info(f"Split markdown into {len(sections)} sections")

    chunks: list[ChunkData] = []
    chunk_index = 0

    for section in sections:
        title = section["title"]
        text = section["text"]
        section_type = section["type"]

        # Skip reference sections
        if skip_references and section_type == "references":
            logger.debug(f"Skipping reference section: {title}")
            continue

        # Skip empty sections
        if not text.strip():
            continue

        # Abstract: single chunk
        if section_type == "abstract":
            token_count = count_tokens(text)
            chunks.append(ChunkData(
                chunk_index=chunk_index,
                chunk_text=text.strip(),
                chunk_type="abstract",
                section_title=title or "Abstract",
                token_count=token_count,
            ))
            chunk_index += 1
            continue

        # Regular sections: split into chunks
        section_chunks = _chunk_section_text(
            text=text,
            section_title=title,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

        for sc in section_chunks:
            sc.chunk_index = chunk_index
            chunks.append(sc)
            chunk_index += 1

    logger.info(f"Created {len(chunks)} chunks from markdown")
    return chunks


def _split_into_sections(markdown: str) -> list[dict]:
    """Split markdown into sections by headings.

    Args:
        markdown: The markdown text.

    Returns:
        List of dicts: {title, text, type, level}.
    """
    sections: list[dict] = []
    lines = markdown.split("\n")

    current_title = ""
    current_level = 0
    current_lines: list[str] = []
    current_type = "text"

    for line in lines:
        heading_match = HEADING_PATTERN.match(line)
        if heading_match:
            # Save previous section
            if current_lines:
                text = "\n".join(current_lines).strip()
                if text:
                    sections.append({
                        "title": current_title,
                        "text": text,
                        "type": current_type,
                        "level": current_level,
                    })

            # Start new section
            current_level = len(heading_match.group(1))
            current_title = heading_match.group(2).strip()
            current_lines = []

            # Determine section type
            title_lower = current_title.lower()
            if _is_abstract(title_lower):
                current_type = "abstract"
            elif _is_references(title_lower):
                current_type = "references"
            else:
                current_type = "text"
        else:
            current_lines.append(line)

    # Save final section
    if current_lines:
        text = "\n".join(current_lines).strip()
        if text:
            sections.append({
                "title": current_title,
                "text": text,
                "type": current_type,
                "level": current_level,
            })

    # If no sections found (no headings), treat entire text as one section
    if not sections and markdown.strip():
        sections.append({
            "title": "",
            "text": markdown.strip(),
            "type": "text",
            "level": 0,
        })

    return sections


def _is_abstract(title_lower: str) -> bool:
    """Check if a section title indicates an abstract."""
    return title_lower in ("abstract", "summary")


def _is_references(title_lower: str) -> bool:
    """Check if a section title indicates a references section."""
    return title_lower in ("references", "bibliography", "works cited")


def _chunk_section_text(
    text: str,
    section_title: str,
    chunk_size: int,
    chunk_overlap: int,
) -> list[ChunkData]:
    """Split a section's text into overlapping token-based chunks.

    Splits on paragraph boundaries first, then on sentence boundaries
    if paragraphs are too large.

    Args:
        text: The section text.
        section_title: The heading of this section.
        chunk_size: Target tokens per chunk.
        chunk_overlap: Overlap tokens between chunks.

    Returns:
        List of ChunkData (chunk_index will be set by caller).
    """
    enc = _get_tokenizer()
    paragraphs = _split_paragraphs(text)

    chunks: list[ChunkData] = []
    current_parts: list[str] = []
    current_tokens = 0

    for para in paragraphs:
        para_tokens = len(enc.encode(para))

        # Check if this is a standalone table
        if _is_table(para) and para_tokens >= MIN_CHUNK_SIZE:
            # Flush current chunk first
            if current_parts:
                chunk_text = "\n\n".join(current_parts)
                token_count = len(enc.encode(chunk_text))
                if token_count >= MIN_CHUNK_SIZE:
                    chunks.append(ChunkData(
                        chunk_index=0,
                        chunk_text=chunk_text,
                        chunk_type="text",
                        section_title=section_title,
                        token_count=token_count,
                    ))
                current_parts = []
                current_tokens = 0

            # Add table as its own chunk
            chunks.append(ChunkData(
                chunk_index=0,
                chunk_text=para,
                chunk_type="table",
                section_title=section_title,
                token_count=para_tokens,
            ))
            continue

        # If adding this paragraph exceeds the limit, flush
        if current_tokens + para_tokens > chunk_size and current_parts:
            chunk_text = "\n\n".join(current_parts)
            token_count = len(enc.encode(chunk_text))
            if token_count >= MIN_CHUNK_SIZE:
                chunks.append(ChunkData(
                    chunk_index=0,
                    chunk_text=chunk_text,
                    chunk_type="text",
                    section_title=section_title,
                    token_count=token_count,
                ))

            # Overlap: keep last paragraph(s) for context
            overlap_parts: list[str] = []
            overlap_tokens = 0
            for p in reversed(current_parts):
                p_tokens = len(enc.encode(p))
                if overlap_tokens + p_tokens > chunk_overlap:
                    break
                overlap_parts.insert(0, p)
                overlap_tokens += p_tokens

            current_parts = overlap_parts
            current_tokens = overlap_tokens

        current_parts.append(para)
        current_tokens += para_tokens

    # Flush remaining
    if current_parts:
        chunk_text = "\n\n".join(current_parts)
        token_count = len(enc.encode(chunk_text))
        if token_count >= MIN_CHUNK_SIZE:
            chunks.append(ChunkData(
                chunk_index=0,
                chunk_text=chunk_text,
                chunk_type="text",
                section_title=section_title,
                token_count=token_count,
            ))

    return chunks


def _split_paragraphs(text: str) -> list[str]:
    """Split text into paragraphs by double newlines.

    Args:
        text: The text to split.

    Returns:
        List of non-empty paragraph strings.
    """
    # Split on blank lines
    parts = re.split(r"\n\s*\n", text)
    return [p.strip() for p in parts if p.strip()]


def _is_table(text: str) -> bool:
    """Check if a paragraph is a markdown table.

    Args:
        text: The paragraph text.

    Returns:
        True if the text appears to be a table.
    """
    lines = text.strip().split("\n")
    if len(lines) < 2:
        return False
    # Check for pipe-delimited rows
    pipe_lines = sum(1 for line in lines if "|" in line)
    return pipe_lines >= len(lines) * 0.5
