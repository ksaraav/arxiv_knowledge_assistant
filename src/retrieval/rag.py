# ============================================
# RAG QA Chain — Grounded Answers with Citations
# ============================================

import logging

from src.api.v1.schemas.search import QAResponse, SearchResult
from src.config import get_settings
from src.llm.gateway import LLMGateway, LLMTask

logger = logging.getLogger(__name__)

RAG_SYSTEM_PROMPT = """You are a research assistant that answers questions based ONLY on the provided source chunks from academic papers.

Rules:
1. Answer ONLY based on the provided sources. If the sources don't contain enough information, say so.
2. Use inline citations in the format [1], [2], etc. referring to the source numbers.
3. Be precise and technical — this is for researchers.
4. When quoting, use the exact text from sources.
5. Structure your answer clearly with paragraphs.
6. Do NOT hallucinate information beyond what the sources contain."""

RAG_USER_TEMPLATE = """Sources:
{sources}

Question: {query}

Provide a grounded answer with inline citations [1], [2], etc.:"""


def _format_sources(results: list[SearchResult]) -> str:
    """Format search results as numbered source context.

    Args:
        results: List of search results to format.

    Returns:
        Formatted string with numbered sources.
    """
    parts: list[str] = []
    for i, r in enumerate(results, 1):
        section = f" (Section: {r.section_title})" if r.section_title else ""
        parts.append(
            f"[{i}] Paper: {r.paper_title}{section}\n"
            f"Type: {r.chunk_type}\n"
            f"Content: {r.chunk_text}\n"
        )
    return "\n".join(parts)


async def generate_answer(
    query: str,
    sources: list[SearchResult],
    gateway: LLMGateway | None = None,
) -> QAResponse:
    """Generate a grounded answer from retrieved source chunks.

    Uses the RAG QA model to synthesize an answer with inline
    citations referencing the provided source chunks.

    Args:
        query: The user's question.
        sources: Retrieved and re-ranked search results.
        gateway: Optional LLM gateway instance.

    Returns:
        QAResponse with answer, sources, model info, and token count.

    Raises:
        Exception: If LLM invocation fails.
    """
    if gateway is None:
        gateway = LLMGateway()

    if not sources:
        return QAResponse(
            answer="No relevant sources found to answer this question.",
            sources=[],
            model="none",
            tokens_used=0,
        )

    settings = get_settings()
    formatted_sources = _format_sources(sources)
    user_msg = RAG_USER_TEMPLATE.format(sources=formatted_sources, query=query)

    from langchain_core.messages import HumanMessage, SystemMessage

    chat_model = gateway.get_chat_model(LLMTask.RAG_QA, temperature=0.0)
    response = await chat_model.ainvoke([
        SystemMessage(content=RAG_SYSTEM_PROMPT),
        HumanMessage(content=user_msg),
    ])

    # Extract token usage from response metadata
    usage = getattr(response, "usage_metadata", None) or {}
    total_tokens = 0
    if isinstance(usage, dict):
        total_tokens = usage.get("total_tokens", 0)

    model_name = f"{settings.llm.rag_qa_provider}/{settings.llm.rag_qa_model}"

    return QAResponse(
        answer=response.content,
        sources=sources,
        model=model_name,
        tokens_used=total_tokens,
    )
