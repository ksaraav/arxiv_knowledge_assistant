# ============================================
# Figure Extractor + Vision Analyzer
# Extract images from PDF, analyze with Vision LLM
# ============================================

import base64
import logging
from pathlib import Path

import pymupdf  # PyMuPDF (fitz)
from pydantic import BaseModel, Field

from src.config import get_settings
from src.config import get_settings
from src.exceptions import FigureAnalysisError, PDFExtractionError
from src.llm.gateway import LLMGateway, LLMTask

logger = logging.getLogger(__name__)

# Minimum image dimensions to skip icons/logos
MIN_IMAGE_WIDTH = 100
MIN_IMAGE_HEIGHT = 100
MIN_IMAGE_AREA = 15000  # width * height


class FigureInfo(BaseModel):
    """Extracted figure information from a PDF."""

    figure_num: int
    image_path: str
    caption: str = ""
    context: str = ""
    page_num: int = 0
    width: int = 0
    height: int = 0


def extract_figures(pdf_path: str | Path, arxiv_id: str) -> list[FigureInfo]:
    """Extract embedded images from a PDF.

    Uses PyMuPDF to find and save images from each page. Skips very
    small images (logos, icons) based on dimension thresholds.

    Args:
        pdf_path: Path to the PDF file.
        arxiv_id: ArXiv paper ID (used for output directory naming).

    Returns:
        List of FigureInfo with paths to extracted images.

    Raises:
        PDFExtractionError: If PDF cannot be read.
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise PDFExtractionError(
            message=f"PDF file not found: {pdf_path}",
            detail="Cannot extract figures from missing PDF",
        )

    # Create output directory for this paper's figures
    settings = get_settings()
    figures_dir = Path(settings.data.figures_dir) / arxiv_id
    figures_dir.mkdir(parents=True, exist_ok=True)

    logger.info(f"Extracting figures from PDF: {pdf_path}")

    try:
        doc = pymupdf.open(str(pdf_path))
    except Exception as e:
        raise PDFExtractionError(
            message=f"Failed to open PDF: {pdf_path.name}",
            detail=str(e),
        )

    figures: list[FigureInfo] = []
    figure_num = 0

    for page_idx in range(len(doc)):
        page = doc[page_idx]
        image_list = page.get_images(full=True)

        for img_info in image_list:
            xref = img_info[0]

            try:
                base_image = doc.extract_image(xref)
            except Exception:
                logger.debug(f"Could not extract image xref={xref} on page {page_idx + 1}")
                continue

            if not base_image or not base_image.get("image"):
                continue

            width = base_image.get("width", 0)
            height = base_image.get("height", 0)

            # Skip small images (icons, logos, decorations)
            if width < MIN_IMAGE_WIDTH or height < MIN_IMAGE_HEIGHT:
                continue
            if width * height < MIN_IMAGE_AREA:
                continue

            figure_num += 1
            ext = base_image.get("ext", "png")
            image_filename = f"fig_{figure_num}.{ext}"
            image_path = figures_dir / image_filename

            # Idempotent: save image
            image_path.write_bytes(base_image["image"])

            # Extract caption and surrounding context from page text
            page_text = page.get_text("text")
            caption, context = _extract_caption_and_context(page_text, figure_num)

            figures.append(FigureInfo(
                figure_num=figure_num,
                image_path=str(image_path),
                caption=caption,
                context=context,
                page_num=page_idx + 1,
                width=width,
                height=height,
            ))

    doc.close()
    logger.info(f"Extracted {len(figures)} figures from {pdf_path.name}")
    return figures


def _extract_caption_and_context(page_text: str, figure_num: int) -> tuple[str, str]:
    """Extract figure caption and surrounding context from page text.

    Looks for patterns like "Figure N:", "Fig. N:", "Fig N." in the text
    and extracts the caption line and ±200 chars of surrounding context.

    Args:
        page_text: Full text from the PDF page.
        figure_num: The figure number to search for.

    Returns:
        Tuple of (caption, surrounding_context).
    """
    import re

    caption = ""
    context = ""

    # Common caption patterns
    patterns = [
        rf"(?i)(?:figure|fig\.?)\s*{figure_num}\s*[:.]?\s*(.*?)(?:\n|$)",
        rf"(?i)(?:figure|fig\.?)\s*{figure_num}\s*[:.]?\s*(.*?)(?:\.\s|\n)",
    ]

    for pattern in patterns:
        match = re.search(pattern, page_text)
        if match:
            caption = match.group(0).strip()
            # Get surrounding context (±200 chars)
            start = max(0, match.start() - 200)
            end = min(len(page_text), match.end() + 200)
            context = page_text[start:end].strip()
            break

    # If no caption found, use a snippet of page text as context
    if not context and page_text:
        context = page_text[:400].strip()

    return caption, context


async def analyze_figures(
    figures: list[FigureInfo],
    gateway: LLMGateway | None = None,
) -> list[dict]:
    """Analyze extracted figures using Vision LLM.

    For each figure, sends the image + caption + context to the Vision LLM
    and returns a text description suitable for inline embedding in markdown.

    Args:
        figures: List of FigureInfo from extract_figures().
        gateway: Optional LLM gateway instance. Creates one if not provided.

    Returns:
        List of dicts: {figure_num, analysis, caption, page_num, image_path}.

    Raises:
        FigureAnalysisError: If vision LLM analysis fails.
    """
    if not figures:
        logger.info("No figures to analyze")
        return []

    if gateway is None:
        gateway = LLMGateway()

    logger.info(f"Analyzing {len(figures)} figures with Vision LLM")

    results = []
    for fig in figures:
        try:
            analysis = await _analyze_single_figure(fig, gateway)
            results.append({
                "figure_num": fig.figure_num,
                "analysis": analysis,
                "caption": fig.caption,
                "page_num": fig.page_num,
                "image_path": fig.image_path,
            })
            logger.info(f"Analyzed figure {fig.figure_num}: {len(analysis)} chars")
        except Exception as e:
            logger.error(f"Failed to analyze figure {fig.figure_num}: {e}")
            # Store partial result with error note
            results.append({
                "figure_num": fig.figure_num,
                "analysis": f"[Figure {fig.figure_num} analysis failed: {e}]",
                "caption": fig.caption,
                "page_num": fig.page_num,
                "image_path": fig.image_path,
            })

    logger.info(f"Completed analysis of {len(results)} figures")
    return results


async def _analyze_single_figure(fig: FigureInfo, gateway: LLMGateway) -> str:
    """Analyze a single figure with the Vision LLM.

    Args:
        fig: FigureInfo with image path, caption, and context.
        gateway: LLM gateway instance.

    Returns:
        Text description of the figure.

    Raises:
        FigureAnalysisError: If the LLM call fails.
    """
    image_path = Path(fig.image_path)
    if not image_path.exists():
        raise FigureAnalysisError(
            message=f"Figure image not found: {image_path}",
            detail="Image file was not saved correctly",
        )

    # Read and encode image as base64
    image_data = image_path.read_bytes()
    base64_image = base64.b64encode(image_data).decode("utf-8")

    # Determine MIME type from extension
    ext = image_path.suffix.lower()
    mime_map = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
    mime_type = mime_map.get(ext, "image/png")

    # Build the prompt
    prompt_parts = [
        "Describe this figure from a research paper in detail. "
        "Focus on what the figure shows, the key takeaways, and any trends or patterns. "
        "Be specific about axes, labels, values, and relationships depicted."
    ]
    if fig.caption:
        prompt_parts.append(f"\nCaption: {fig.caption}")
    if fig.context:
        prompt_parts.append(f"\nSurrounding context: {fig.context}")

    prompt_text = "\n".join(prompt_parts)

    # Build message with image content
    from langchain_core.messages import HumanMessage

    message = HumanMessage(
        content=[
            {"type": "text", "text": prompt_text},
            {
                "type": "image_url",
                "image_url": {"url": f"data:{mime_type};base64,{base64_image}"},
            },
        ]
    )

    try:
        chat_model = gateway.get_chat_model(LLMTask.VISION)
        response = await chat_model.ainvoke([message])
        return response.content.strip()
    except Exception as e:
        raise FigureAnalysisError(
            message=f"Vision LLM failed for figure {fig.figure_num}",
            detail=str(e),
        )
