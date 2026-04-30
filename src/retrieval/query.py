# ============================================
# Query Rewriter — LLM-powered query expansion
# ============================================

import logging

from src.config import get_settings
from src.llm.gateway import LLMGateway, LLMTask

logger = logging.getLogger(__name__)

REWRITE_SYSTEM_PROMPT = """You are a query rewriter for an academic paper search system.
Given a user query, rewrite it into 2-3 precise search queries optimized for retrieving
relevant sections from ArXiv research papers.

Rules:
- Expand abbreviations and ambiguous terms
- Make implicit context explicit
- If the query references "it" or "this", use the provided paper context
- Return ONLY the rewritten queries, one per line
- Do NOT include numbering, bullets, or explanations"""

REWRITE_USER_TEMPLATE = """Original query: {query}
{context}
Rewrite into 2-3 precise search queries:"""


async def rewrite_query(
    query: str,
    paper_title: str | None = None,
    chat_history: list[str] | None = None,
    gateway: LLMGateway | None = None,
) -> list[str]:
    """Rewrite a user query into multiple optimized search queries.

    Handles follow-up questions, ambiguous terms, and abbreviations
    by using the LLM to generate 2-3 query variations.

    Args:
        query: The original user query.
        paper_title: Optional paper title for context.
        chat_history: Optional recent chat messages for context.
        gateway: Optional LLM gateway instance.

    Returns:
        List of rewritten queries (includes original as first element).
    """
    if gateway is None:
        gateway = LLMGateway()

    context_parts: list[str] = []
    if paper_title:
        context_parts.append(f"Paper context: {paper_title}")
    if chat_history:
        recent = chat_history[-3:]
        context_parts.append(f"Recent conversation: {'; '.join(recent)}")

    context = "\n".join(context_parts) if context_parts else ""
    user_msg = REWRITE_USER_TEMPLATE.format(query=query, context=context)

    try:
        chat_model = gateway.get_chat_model(LLMTask.RAG_QA, temperature=0.0)
        from langchain_core.messages import HumanMessage, SystemMessage

        response = await chat_model.ainvoke([
            SystemMessage(content=REWRITE_SYSTEM_PROMPT),
            HumanMessage(content=user_msg),
        ])

        rewritten = [
            line.strip()
            for line in response.content.strip().split("\n")
            if line.strip()
        ]

        if not rewritten:
            return [query]

        # Always include original query
        return [query] + rewritten

    except Exception as e:
        logger.warning(f"Query rewrite failed, using original: {e}")
        return [query]
