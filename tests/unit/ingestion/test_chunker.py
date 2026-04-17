# ============================================
# Unit Tests — Section-Aware Chunker
# ============================================

import pytest

from src.ingestion.chunker import (
    ChunkData,
    chunk_markdown,
    count_tokens,
    _split_into_sections,
    _is_table,
)


class TestCountTokens:
    """Tests for token counting."""

    def test_empty_string(self):
        assert count_tokens("") == 0

    def test_simple_text(self):
        tokens = count_tokens("hello world")
        assert tokens == 2

    def test_longer_text(self):
        tokens = count_tokens("The quick brown fox jumps over the lazy dog")
        assert tokens > 5


class TestSplitIntoSections:
    """Tests for markdown section splitting."""

    def test_single_section(self):
        md = "Just some text without headings."
        sections = _split_into_sections(md)
        assert len(sections) == 1
        assert sections[0]["type"] == "text"

    def test_multiple_sections(self):
        md = """# Title

## Abstract

Abstract text here.

## 1 Introduction

Intro text here.

## References

1. Some ref
"""
        sections = _split_into_sections(md)
        titles = [s["title"] for s in sections]
        assert "Abstract" in titles
        assert "1 Introduction" in titles
        assert "References" in titles

    def test_abstract_detection(self):
        md = """## Abstract

Some abstract text.

## Introduction

Some intro.
"""
        sections = _split_into_sections(md)
        abstract = [s for s in sections if s["type"] == "abstract"]
        assert len(abstract) == 1

    def test_references_detection(self):
        md = """## Content

Text.

## References

Refs.
"""
        sections = _split_into_sections(md)
        refs = [s for s in sections if s["type"] == "references"]
        assert len(refs) == 1


class TestChunkMarkdown:
    """Tests for the main chunking function."""

    def test_empty_markdown(self):
        assert chunk_markdown("") == []

    def test_skips_references(self):
        md = """## Abstract

""" + "This is a long abstract with enough tokens to pass the minimum threshold. " * 10 + """

## References

1. Reference one
2. Reference two
"""
        chunks = chunk_markdown(md, skip_references=True)
        ref_chunks = [c for c in chunks if c.section_title.lower() == "references"]
        assert len(ref_chunks) == 0

    def test_abstract_chunk_type(self):
        md = """## Abstract

""" + "This is a sufficiently long abstract text for testing purposes. " * 5 + """

## Introduction

Some intro text.
"""
        chunks = chunk_markdown(md)
        abstract_chunks = [c for c in chunks if c.chunk_type == "abstract"]
        assert len(abstract_chunks) == 1

    def test_chunk_indices_sequential(self):
        md = """## Section 1

""" + "Content for section one. " * 50 + """

## Section 2

""" + "Content for section two. " * 50

        chunks = chunk_markdown(md)
        indices = [c.chunk_index for c in chunks]
        assert indices == list(range(len(chunks)))

    def test_section_titles_preserved(self):
        md = """## 3.2 Attention Mechanism

""" + "The attention mechanism is a key component. " * 20

        chunks = chunk_markdown(md)
        for c in chunks:
            assert c.section_title == "3.2 Attention Mechanism"


class TestIsTable:
    """Tests for table detection."""

    def test_markdown_table(self):
        table = """| Name | Value |
|------|-------|
| A    | 1     |
| B    | 2     |"""
        assert _is_table(table) is True

    def test_not_a_table(self):
        assert _is_table("Just regular text.") is False

    def test_single_line(self):
        assert _is_table("| single line |") is False
