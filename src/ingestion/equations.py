# ============================================
# Equation Converter — LaTeX → Text Description
# Keeps both LaTeX and natural language description
# ============================================

import logging
import re

from src.llm.gateway import LLMGateway, LLMTask

logger = logging.getLogger(__name__)

# Regex patterns for LaTeX equations
DISPLAY_MATH_PATTERNS = [
    re.compile(r"\$\$(.*?)\$\$", re.DOTALL),
    re.compile(r"\\begin\{equation\}(.*?)\\end\{equation\}", re.DOTALL),
    re.compile(r"\\begin\{align\}(.*?)\\end\{align\}", re.DOTALL),
    re.compile(r"\\begin\{align\*\}(.*?)\\end\{align\*\}", re.DOTALL),
    re.compile(r"\\begin\{gather\}(.*?)\\end\{gather\}", re.DOTALL),
]

# Inline math: $...$ (single dollar signs, not double)
INLINE_MATH_PATTERN = re.compile(r"(?<!\$)\$(?!\$)(.*?)(?<!\$)\$(?!\$)")

# Batch size for LLM calls
EQUATION_BATCH_SIZE = 10


def find_equations(markdown: str) -> list[dict]:
    """Find all LaTeX equations in markdown text.

    Identifies both display math ($$...$$, equation environments) and
    inline math ($...$). Returns unique equations with their positions.

    Args:
        markdown: The markdown text to search.

    Returns:
        List of dicts: {latex, match_text, start, end, is_display}.
    """
    equations: list[dict] = []
    seen: set[str] = set()

    # Display math
    for pattern in DISPLAY_MATH_PATTERNS:
        for match in pattern.finditer(markdown):
            latex = match.group(1).strip()
            if latex and latex not in seen and len(latex) > 3:
                seen.add(latex)
                equations.append({
                    "latex": latex,
                    "match_text": match.group(0),
                    "start": match.start(),
                    "end": match.end(),
                    "is_display": True,
                })

    # Inline math (only substantial ones, skip trivial like $x$ or $n$)
    for match in INLINE_MATH_PATTERN.finditer(markdown):
        latex = match.group(1).strip()
        if latex and latex not in seen and len(latex) > 5:
            seen.add(latex)
            equations.append({
                "latex": latex,
                "match_text": match.group(0),
                "start": match.start(),
                "end": match.end(),
                "is_display": False,
            })

    logger.info(f"Found {len(equations)} equations in markdown")
    return equations


async def describe_equations(
    equations: list[dict],
    gateway: LLMGateway | None = None,
) -> list[dict]:
    """Generate natural language descriptions for LaTeX equations.

    Batches equations into groups for efficiency. Each equation gets
    a text description while preserving the original LaTeX.

    Args:
        equations: List of equation dicts from find_equations().
        gateway: Optional LLM gateway. Creates one if not provided.

    Returns:
        Same list with added 'description' field.
    """
    if not equations:
        return []

    if gateway is None:
        gateway = LLMGateway()

    logger.info(f"Describing {len(equations)} equations with LLM")

    # Process in batches
    for i in range(0, len(equations), EQUATION_BATCH_SIZE):
        batch = equations[i:i + EQUATION_BATCH_SIZE]
        try:
            descriptions = await _describe_batch(batch, gateway)
            for eq, desc in zip(batch, descriptions):
                eq["description"] = desc
        except Exception as e:
            logger.error(f"Failed to describe equation batch {i}: {e}")
            for eq in batch:
                eq["description"] = ""

    return equations


async def _describe_batch(
    equations: list[dict],
    gateway: LLMGateway,
) -> list[str]:
    """Describe a batch of equations using the LLM.

    Args:
        equations: Batch of equation dicts.
        gateway: LLM gateway instance.

    Returns:
        List of text descriptions, one per equation.
    """
    from langchain_core.messages import HumanMessage

    prompt_parts = [
        "For each of the following LaTeX equations from a research paper, "
        "provide a brief plain-English description (1-2 sentences). "
        "Return ONLY the descriptions, one per line, in the same order.\n"
    ]

    for i, eq in enumerate(equations, 1):
        prompt_parts.append(f"{i}. {eq['latex']}")

    prompt = "\n".join(prompt_parts)

    chat_model = gateway.get_chat_model(LLMTask.RAG_QA)
    response = await chat_model.ainvoke([HumanMessage(content=prompt)])

    # Parse response: one description per line
    lines = [line.strip() for line in response.content.strip().split("\n") if line.strip()]

    # Remove numbering prefixes like "1. " or "1) "
    cleaned = []
    for line in lines:
        cleaned_line = re.sub(r"^\d+[\.\)]\s*", "", line)
        cleaned.append(cleaned_line)

    # Pad if LLM returned fewer lines than expected
    while len(cleaned) < len(equations):
        cleaned.append("")

    return cleaned[:len(equations)]


def enrich_markdown_with_equations(
    markdown: str,
    equations: list[dict],
) -> str:
    """Insert equation descriptions alongside the original LaTeX.

    For display equations, adds a description line below.
    For inline equations, the LaTeX is kept as-is (descriptions stored for search).

    Args:
        markdown: The original markdown text.
        equations: Equations with 'description' field from describe_equations().

    Returns:
        Enriched markdown with equation descriptions.
    """
    if not equations:
        return markdown

    # Process display equations only (inline ones are too disruptive to annotate)
    display_eqs = [eq for eq in equations if eq.get("is_display") and eq.get("description")]

    # Sort by position in reverse to not invalidate offsets
    display_eqs.sort(key=lambda eq: eq["start"], reverse=True)

    for eq in display_eqs:
        desc = eq["description"]
        match_text = eq["match_text"]
        # Insert description after the equation block
        replacement = f"{match_text}\n\n> *Equation: {desc}*\n"
        markdown = markdown[:eq["start"]] + replacement + markdown[eq["end"]:]

    return markdown
