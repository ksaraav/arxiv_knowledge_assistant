# ============================================
# Unit Tests — Content Merger
# ============================================

from src.ingestion.merger import (
    merge_figures_inline,
    merge_all_content,
    _format_figure_block,
)


class TestMergeFiguresInline:
    """Tests for inline figure merging."""

    def test_no_figures_returns_original(self):
        md = "# Title\n\nSome text."
        result = merge_figures_inline(md, [])
        assert result == md

    def test_replaces_image_placeholder(self):
        md = "Text before\n\n![](image.png)\n\nText after"
        analyses = [
            {
                "figure_num": 1,
                "analysis": "This figure shows a bar chart.",
                "caption": "Figure 1: Results",
                "page_num": 1,
                "image_path": "data/figures/test/fig_1.png",
            }
        ]
        result = merge_figures_inline(md, analyses)
        assert "📊 Figure 1" in result
        assert "bar chart" in result
        assert "![](image.png)" not in result

    def test_preserves_text_around_placeholder(self):
        md = "Text before\n\n![](image.png)\n\nText after"
        analyses = [
            {
                "figure_num": 1,
                "analysis": "Description",
                "caption": "",
                "page_num": 1,
                "image_path": "path",
            }
        ]
        result = merge_figures_inline(md, analyses)
        assert "Text before" in result
        assert "Text after" in result

    def test_no_placeholders_appends_at_end(self):
        md = "# Title\n\nText with no images."
        analyses = [
            {
                "figure_num": 1,
                "analysis": "A figure description.",
                "caption": "Fig 1",
                "page_num": 1,
                "image_path": "path",
            }
        ]
        result = merge_figures_inline(md, analyses)
        assert "Figure Descriptions" in result
        assert "A figure description." in result


class TestFormatFigureBlock:
    """Tests for figure block formatting."""

    def test_with_caption_and_analysis(self):
        analysis = {
            "figure_num": 1,
            "analysis": "Shows accuracy over time.",
            "caption": "Figure 1: Accuracy results",
        }
        result = _format_figure_block(analysis)
        assert "📊 Figure 1" in result
        assert "Accuracy results" in result
        assert "accuracy over time" in result

    def test_without_caption(self):
        analysis = {
            "figure_num": 2,
            "analysis": "A confusion matrix.",
            "caption": "",
        }
        result = _format_figure_block(analysis)
        assert "📊 Figure 2" in result
        assert "confusion matrix" in result


class TestMergeAllContent:
    """Tests for the full merge function."""

    def test_uses_equation_markdown_when_provided(self):
        original = "Original text"
        equation_enriched = "Equation-enriched text ![](fig.png)"
        analyses = [
            {
                "figure_num": 1,
                "analysis": "Fig desc",
                "caption": "",
                "page_num": 1,
                "image_path": "path",
            }
        ]
        result = merge_all_content(original, analyses, equation_markdown=equation_enriched)
        assert "Equation-enriched" in result
        assert "Original text" not in result
