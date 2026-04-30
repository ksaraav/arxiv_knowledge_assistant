# ============================================
# Dataset Generator — AI-Generated Q&A Pairs
# ============================================
"""Auto-generate evaluation Q&A pairs from ingested paper content.

Uses LLM to read paper chunks and produce diverse question/answer pairs
suitable for RAG evaluation. Supports multiple generation strategies.
"""

import json
import logging
from enum import Enum

from src.db.models import Chunk
from src.db.session import get_async_session
from src.ingestion.store import get_paper_by_arxiv_id
from src.llm.gateway import LLMGateway, LLMTask
from src.observability.dataset_manager import (
    add_items,
    create_dataset,
    get_dataset,
    verify_paper_ingested,
)

logger = logging.getLogger(__name__)


class GenerationStrategy(str, Enum):
    """Strategy for generating evaluation questions."""

    FACTUAL = "factual"
    CONCEPTUAL = "conceptual"
    COMPARATIVE = "comparative"
    ADVERSARIAL = "adversarial"
    MIXED = "mixed"


_STRATEGY_PROMPTS: dict[GenerationStrategy, str] = {
    GenerationStrategy.FACTUAL: (
        "Generate factual questions that can be answered directly from the text. "
        "Focus on specific numbers, names, methods, and results."
    ),
    GenerationStrategy.CONCEPTUAL: (
        "Generate conceptual questions that require understanding of ideas, "
        "motivations, and relationships between concepts in the text."
    ),
    GenerationStrategy.COMPARATIVE: (
        "Generate questions that compare methods, results, or approaches "
        "mentioned in the text with alternatives or baselines."
    ),
    GenerationStrategy.ADVERSARIAL: (
        "Generate tricky questions that might tempt the system to hallucinate. "
        "Include questions about things NOT in the text, edge cases, "
        "and questions with subtle incorrect assumptions."
    ),
    GenerationStrategy.MIXED: (
        "Generate a diverse mix of factual, conceptual, comparative, "
        "and reasoning questions that test different aspects of comprehension."
    ),
}

_GENERATION_PROMPT = """You are an expert evaluator creating test questions for a RAG system that answers questions about research papers.

─────────────────────────────────────
PAPER OVERVIEW
─────────────────────────────────────
Title: {title}
Authors: {authors}
ArXiv ID: {arxiv_id}
Published: {published_date}
Categories: {categories}

Abstract:
{abstract}

─────────────────────────────────────
INSTRUCTIONS
─────────────────────────────────────
Using the paper overview above for high-level context, generate {num_questions} question-answer pairs based ONLY on the chunk excerpts provided below.

**Strategy**: {strategy_instruction}

**Important**:
- The abstract and paper overview are provided so you understand the paper's theme, scope, and terminology.
- However, every answer MUST be directly supported by the chunk excerpts below — do NOT answer from the abstract alone unless a chunk also covers it.
- Questions should reference the paper naturally (e.g., "In this paper, what..." or "What method does the paper propose for...").
- Ensure questions span different sections of the paper for broad coverage.

**Rules**:
1. Each answer MUST be fully grounded in the provided chunk excerpts.
2. Answers should be 1-3 sentences, concise but complete.
3. Questions should be diverse — cover different sections (abstract, methodology, results, discussion, etc.).
4. Do NOT generate questions that cannot be answered from the given chunks.
5. For adversarial questions, include the correct answer (e.g., "This is not discussed in the paper.").
6. Prioritise key sections: Methods (technical detail), Results (specific findings), Introduction (motivation).
7. Use the paper's terminology and notation as it appears in the chunks.

─────────────────────────────────────
CHUNK EXCERPTS FROM THE PAPER
─────────────────────────────────────
{context}

─────────────────────────────────────
OUTPUT FORMAT
─────────────────────────────────────
**Respond with ONLY valid JSON** in this exact format:
```json
[
  {{
    "question": "Your question here?",
    "expected_answer": "The answer based on the chunk excerpts.",
    "difficulty": "easy|medium|hard",
    "category": "factual|conceptual|comparative|adversarial",
    "source_section": "The section the question is based on"
  }}
]
```

Generate exactly {num_questions} items."""


async def generate_dataset(
    arxiv_id: str,
    variant: str = "auto",
    num_questions: int = 10,
    strategy: GenerationStrategy = GenerationStrategy.MIXED,
    gateway: LLMGateway | None = None,
) -> dict:
    """Auto-generate an evaluation dataset from a paper's content.

    Retrieves chunks from the paper, uses LLM to generate Q&A pairs,
    and stores them in a LangFuse dataset.

    Args:
        arxiv_id: The ArXiv paper identifier.
        variant: Dataset variant name (defaults to "auto").
        num_questions: Number of Q&A pairs to generate.
        strategy: Question generation strategy.
        gateway: Optional LLM gateway instance.

    Returns:
        Dict with created dataset info and generated items.

    Raises:
        ValueError: If the paper has not been ingested.
        RuntimeError: If Q&A generation fails.
    """
    if gateway is None:
        gateway = LLMGateway()

    await verify_paper_ingested(arxiv_id)

    logger.info(
        f"Generating {num_questions} Q&A pairs for {arxiv_id} "
        f"(strategy={strategy.value}, variant={variant})"
    )

    # Step 1: Retrieve paper metadata and chunks
    paper_data = await _retrieve_paper_chunks(arxiv_id)

    if not paper_data:
        raise RuntimeError(
            f"No chunks found for paper {arxiv_id}. "
            f"Ensure the paper has been indexed."
        )

    # Step 2: Generate Q&A pairs via LLM
    qa_pairs = await _generate_qa_pairs(
        paper_data=paper_data,
        num_questions=num_questions,
        strategy=strategy,
        gateway=gateway,
    )

    if not qa_pairs:
        raise RuntimeError(
            f"LLM failed to generate Q&A pairs for {arxiv_id}."
        )

    # Step 3: Create dataset in LangFuse (or use existing)
    try:
        dataset_info = await create_dataset(
            arxiv_id=arxiv_id,
            description=(
                f"Auto-generated ({strategy.value}) evaluation dataset "
                f"for paper {arxiv_id}"
            ),
        )
    except ValueError as e:
        if "already exists" in str(e):
            logger.info("Dataset already exists, adding items to it")
            dataset_info = get_dataset(arxiv_id)
        else:
            raise

    # Step 4: Add generated items to the dataset
    items_to_add = [
        {
            "question": qa["question"],
            "expected_answer": qa["expected_answer"],
            "metadata": {
                "difficulty": qa.get("difficulty", "medium"),
                "category": qa.get("category", strategy.value),
                "source_section": qa.get("source_section", "unknown"),
                "generated_by": "llm",
                "strategy": strategy.value,
                "variant": variant,
            },
        }
        for qa in qa_pairs
    ]

    created_items = add_items(
        arxiv_id=arxiv_id,
        items=items_to_add,
    )

    result = {
        "arxiv_id": arxiv_id,
        "variant": variant,
        "dataset_name": dataset_info["name"],
        "strategy": strategy.value,
        "requested": num_questions,
        "generated": len(created_items),
        "items": created_items,
    }

    logger.info(
        f"Generated {len(created_items)} Q&A pairs for {arxiv_id} "
        f"(variant={variant})"
    )
    return result


async def _retrieve_paper_chunks(
    arxiv_id: str,
    max_chunks: int = 15,
) -> dict:
    """Retrieve paper metadata and chunks from the database.

    Fetches paper details (title, abstract, authors) and all chunks
    ordered by chunk_index, giving full sequential coverage.

    Args:
        arxiv_id: The ArXiv paper identifier.
        max_chunks: Maximum number of chunks to include.

    Returns:
        Dict with 'paper' metadata and 'chunks_text' string.
        Empty dict if paper not found.
    """
    from sqlalchemy import select

    async for session in get_async_session():
        paper = await get_paper_by_arxiv_id(session, arxiv_id)
        if paper is None:
            logger.warning(f"Paper {arxiv_id} not found in DB")
            return {}

        result = await session.execute(
            select(Chunk)
            .where(Chunk.paper_id == paper.id)
            .order_by(Chunk.chunk_index)
        )
        chunks = result.scalars().all()

        if not chunks:
            logger.warning(f"No chunks found for paper {arxiv_id}")
            return {}

        # Sample evenly across the paper for diverse coverage
        if len(chunks) > max_chunks:
            step = len(chunks) / max_chunks
            sampled = [chunks[int(i * step)] for i in range(max_chunks)]
        else:
            sampled = list(chunks)

        logger.info(
            f"Retrieved {len(sampled)}/{len(chunks)} chunks for {arxiv_id}"
        )

        # Format each chunk with its section context
        formatted_parts: list[str] = []
        for c in sampled:
            header_parts: list[str] = []
            if c.section_title:
                header_parts.append(f"Section: {c.section_title}")
            if c.chunk_type:
                header_parts.append(f"Type: {c.chunk_type}")
            if c.page_num is not None:
                header_parts.append(f"Page: {c.page_num}")

            header = " | ".join(header_parts) if header_parts else "Unknown section"
            formatted_parts.append(f"[{header}]\n{c.chunk_text}")

        # Extract paper metadata
        authors = paper.authors or []
        if isinstance(authors, list):
            authors_str = ", ".join(authors[:10])
            if len(authors) > 10:
                authors_str += f" (+{len(authors) - 10} more)"
        else:
            authors_str = str(authors)

        categories = paper.categories or []
        categories_str = ", ".join(categories) if isinstance(categories, list) else str(categories)

        return {
            "paper": {
                "title": paper.title or "Unknown",
                "authors": authors_str,
                "abstract": paper.abstract or "Not available",
                "published_date": paper.published_date or "Unknown",
                "categories": categories_str,
                "arxiv_id": arxiv_id,
            },
            "chunks_text": "\n\n---\n\n".join(formatted_parts),
            "total_chunks": len(chunks),
            "sampled_chunks": len(sampled),
        }

    return {}


async def _generate_qa_pairs(
    paper_data: dict,
    num_questions: int,
    strategy: GenerationStrategy,
    gateway: LLMGateway,
) -> list[dict]:
    """Use LLM to generate Q&A pairs from paper context and chunks.

    Args:
        paper_data: Dict with 'paper' metadata and 'chunks_text'.
        num_questions: Number of Q&A pairs to generate.
        strategy: Generation strategy.
        gateway: LLM gateway instance.

    Returns:
        List of dicts with 'question', 'expected_answer',
        'difficulty', 'category', 'source_section' keys.
    """
    strategy_instruction = _STRATEGY_PROMPTS[strategy]
    paper = paper_data["paper"]

    prompt = _GENERATION_PROMPT.format(
        title=paper["title"],
        authors=paper["authors"],
        arxiv_id=paper["arxiv_id"],
        published_date=paper["published_date"],
        categories=paper["categories"],
        abstract=paper["abstract"],
        num_questions=num_questions,
        strategy_instruction=strategy_instruction,
        context=paper_data["chunks_text"][:12000],
    )

    try:
        chat_model = gateway.get_chat_model(LLMTask.EVALUATION)
        response = await chat_model.ainvoke(prompt)
        content = response.content.strip()

        # Extract JSON from response (handle markdown code blocks)
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()

        qa_pairs = json.loads(content)

        if not isinstance(qa_pairs, list):
            logger.error(f"LLM returned non-list response: {type(qa_pairs)}")
            return []

        # Validate each item has required fields
        valid_pairs: list[dict] = []
        for i, pair in enumerate(qa_pairs):
            if "question" in pair and "expected_answer" in pair:
                valid_pairs.append({
                    "question": pair["question"],
                    "expected_answer": pair["expected_answer"],
                    "difficulty": pair.get("difficulty", "medium"),
                    "category": pair.get("category", strategy.value),
                    "source_section": pair.get("source_section", "unknown"),
                })
            else:
                logger.warning(f"Skipping invalid Q&A pair at index {i}")

        logger.info(
            f"LLM generated {len(valid_pairs)}/{num_questions} valid Q&A pairs"
        )
        return valid_pairs

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse LLM response as JSON: {e}")
        return []
    except Exception as e:
        logger.error(f"Q&A generation failed: {e}")
        return []
