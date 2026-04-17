# ============================================
# Unit Tests — Equation Converter
# ============================================

from src.ingestion.equations import (
    find_equations,
    enrich_markdown_with_equations,
)


class TestFindEquations:
    """Tests for LaTeX equation detection."""

    def test_display_math_double_dollar(self):
        md = "Text before $$E = mc^2$$ text after"
        eqs = find_equations(md)
        assert len(eqs) >= 1
        assert any(eq["latex"] == "E = mc^2" for eq in eqs)

    def test_equation_environment(self):
        md = r"Text \begin{equation}x^2 + y^2 = z^2\end{equation} more text"
        eqs = find_equations(md)
        assert len(eqs) >= 1

    def test_skips_trivial_inline_math(self):
        md = "The variable $x$ is used."
        eqs = find_equations(md)
        # $x$ is too short (len=1), should be skipped
        assert len(eqs) == 0

    def test_no_equations(self):
        md = "Just plain text without any math."
        eqs = find_equations(md)
        assert len(eqs) == 0

    def test_deduplicates(self):
        md = "$$E = mc^2$$ and again $$E = mc^2$$"
        eqs = find_equations(md)
        latex_values = [eq["latex"] for eq in eqs]
        assert latex_values.count("E = mc^2") == 1


class TestEnrichMarkdownWithEquations:
    """Tests for equation description insertion."""

    def test_inserts_description_after_display_equation(self):
        md = "Text before\n\n$$E = mc^2$$\n\nText after"
        equations = [
            {
                "latex": "E = mc^2",
                "match_text": "$$E = mc^2$$",
                "start": md.index("$$E"),
                "end": md.index("$$E") + len("$$E = mc^2$$"),
                "is_display": True,
                "description": "Energy equals mass times speed of light squared",
            }
        ]
        result = enrich_markdown_with_equations(md, equations)
        assert "Equation: Energy equals mass" in result
        assert "$$E = mc^2$$" in result  # Original preserved

    def test_no_change_for_inline_equations(self):
        md = "The formula $E=mc^2$ is famous."
        equations = [
            {
                "latex": "E=mc^2",
                "match_text": "$E=mc^2$",
                "start": md.index("$E"),
                "end": md.index("$E") + len("$E=mc^2$"),
                "is_display": False,
                "description": "Energy equals mass times c squared",
            }
        ]
        result = enrich_markdown_with_equations(md, equations)
        assert result == md  # No changes for inline

    def test_empty_equations(self):
        md = "No equations here."
        assert enrich_markdown_with_equations(md, []) == md
