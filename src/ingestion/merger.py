# ============================================
# Content Merger — Inline Figure Descriptions
# Replaces image placeholders with Vision LLM descriptions
# ============================================

import logging
import re

logger = logging.getLogger(__name__)

# Pattern to match PyMuPDF4LLM image placeholders: ![alt](image_path)
IMAGE_PLACEHOLDER_PATTERN = re.compile(
    r"!\[([^\]]*)\]\(([^)]+\.(png|jpg|jpeg|gif|bmp|tiff))\)",
    re.IGNORECASE,
)


def merge_figures_inline(
    markdown: str,
    figure_analyses: list[dict],
) -> str:
    """Replace image placeholders in markdown with figure descriptions.

    PyMuPDF4LLM inserts placeholders like ![](image.png) at the exact position
    where figures appear in the PDF. This function replaces each placeholder
    with a structured blockquote containing the Vision LLM analysis, preserving
    the document's reading flow for better chunking.

    Args:
        markdown: Markdown text with image placeholders from PyMuPDF4LLM.
        figure_analyses: List of dicts with keys:
            figure_num, analysis, caption, page_num, image_path.

    Returns:
        Enriched markdown with figure descriptions inline.
    """
    if not figure_analyses:
        logger.info("No figure analyses to merge")
        return markdown

    # Build lookup by figure number
    analyses_by_num: dict[int, dict] = {}
    for fa in figure_analyses:
        analyses_by_num[fa["figure_num"]] = fa

    # Find all image placeholders
    placeholders = list(IMAGE_PLACEHOLDER_PATTERN.finditer(markdown))
    if not placeholders:
        logger.info("No image placeholders found in markdown")
        # If no placeholders but we have analyses, append at end as fallback
        if figure_analyses:
            return _append_figures_at_end(markdown, figure_analyses)
        return markdown

    logger.info(f"Found {len(placeholders)} image placeholders, {len(figure_analyses)} analyses")

    # Replace placeholders in reverse order (to preserve string offsets)
    # Match placeholders to figure analyses by order
    replaced_count = 0
    result = markdown

    # Sort placeholders by position (already in order from finditer)
    for i, match in enumerate(reversed(placeholders)):
        fig_num = len(placeholders) - i  # 1-indexed from top
        analysis = analyses_by_num.get(fig_num)

        if analysis and analysis.get("analysis"):
            replacement = _format_figure_block(analysis)
            result = result[:match.start()] + replacement + result[match.end():]
            replaced_count += 1
        else:
            # Keep placeholder as-is if no analysis available
            logger.debug(f"No analysis for figure {fig_num}, keeping placeholder")

    # Handle any unmatched analyses (more analyses than placeholders)
    if len(figure_analyses) > len(placeholders):
        unmatched = [
            fa for fa in figure_analyses
            if fa["figure_num"] > len(placeholders)
        ]
        if unmatched:
            result = _append_figures_at_end(result, unmatched)

    logger.info(f"Merged {replaced_count} figure descriptions inline")
    return result


def _format_figure_block(analysis: dict) -> str:
    """Format a figure analysis as a markdown blockquote block.

    Args:
        analysis: Dict with figure_num, analysis, caption.

    Returns:
        Formatted markdown blockquote string.
    """
    fig_num = analysis.get("figure_num", "?")
    caption = analysis.get("caption", "")
    description = analysis.get("analysis", "")

    lines = [
        f"",
        f"> **📊 Figure {fig_num}**",
    ]
    if caption:
        lines.append(f"> *{caption}*")
    if description:
        # Wrap each line of the description in blockquote
        for desc_line in description.split("\n"):
            lines.append(f"> {desc_line}")
    lines.append(f"")

    return "\n".join(lines)


def _append_figures_at_end(markdown: str, figures: list[dict]) -> str:
    """Append figure descriptions at the end of markdown as fallback.

    Used when image placeholders couldn't be matched to analyses.

    Args:
        markdown: The markdown text.
        figures: List of figure analysis dicts.

    Returns:
        Markdown with figure descriptions appended.
    """
    sections = [markdown.rstrip(), "", "---", "", "## Figure Descriptions", ""]

    for fig in figures:
        sections.append(_format_figure_block(fig))

    return "\n".join(sections)


def merge_all_content(
    markdown: str,
    figure_analyses: list[dict],
    equation_markdown: str | None = None,
) -> str:
    """Merge all enriched content into final markdown.

    Combines: base markdown + inline figure descriptions + equation descriptions.
    If equation enrichment was done separately, uses that as the base.

    Args:
        markdown: Original or equation-enriched markdown.
        figure_analyses: Vision LLM figure analysis results.
        equation_markdown: Optional equation-enriched markdown (overrides base).

    Returns:
        Final enriched markdown ready for chunking.
    """
    base = equation_markdown if equation_markdown else markdown
    result = merge_figures_inline(base, figure_analyses)
    logger.info(f"Final merged markdown: {len(result)} chars")
    return result
