# ============================================
# Metrics — RAGAS-style Evaluation Metrics
# ============================================
"""LLM-as-judge metrics for RAG quality evaluation.

Implements four core metrics:
- Answer Correctness: semantic similarity between generated and expected answers
- Faithfulness: whether the answer is grounded in the retrieved contexts
- Answer Relevancy: whether the answer addresses the question
- Context Precision: whether retrieved contexts are relevant to the question
"""

import logging

from langchain_core.messages import HumanMessage, SystemMessage

from src.llm.gateway import LLMGateway, LLMTask

logger = logging.getLogger(__name__)

# Quality thresholds for alerting
THRESHOLDS: dict[str, float] = {
    "answer_correctness": 0.7,
    "faithfulness": 0.8,
    "answer_relevancy": 0.7,
    "context_precision": 0.6,
}

SCORE_SYSTEM_PROMPT = (
    "You are an evaluation judge. You score text on a 0.0 to 1.0 scale. "
    "Respond with ONLY a single decimal number, nothing else."
)


async def compute_answer_correctness(
    generated: str,
    expected: str,
    gateway: LLMGateway,
) -> float:
    """Compute semantic correctness of generated vs expected answer.

    Uses LLM-as-judge to score how well the generated answer
    matches the expected ground truth on a 0-1 scale.

    Args:
        generated: The RAG-generated answer.
        expected: The ground truth expected answer.
        gateway: LLM gateway for scoring.

    Returns:
        Float score between 0.0 and 1.0.
    """
    prompt = (
        f"Score how well the Generated Answer matches the Expected Answer.\n"
        f"Consider semantic meaning, not exact wording.\n\n"
        f"Expected Answer: {expected}\n\n"
        f"Generated Answer: {generated}\n\n"
        f"Score (0.0 to 1.0):"
    )
    return await _llm_score(prompt, gateway)


async def compute_faithfulness(
    answer: str,
    contexts: list[str],
    gateway: LLMGateway,
) -> float:
    """Compute whether the answer is grounded in the provided contexts.

    Checks that every claim in the answer can be attributed to
    the retrieved context chunks.

    Args:
        answer: The generated answer to evaluate.
        contexts: List of context chunk texts used for generation.
        gateway: LLM gateway for scoring.

    Returns:
        Float score between 0.0 and 1.0.
    """
    if not contexts:
        return 0.0

    context_text = "\n---\n".join(contexts[:5])
    prompt = (
        f"Score whether the Answer is fully supported by the Contexts.\n"
        f"1.0 = every claim is supported. 0.0 = claims not in contexts.\n\n"
        f"Contexts:\n{context_text}\n\n"
        f"Answer: {answer}\n\n"
        f"Score (0.0 to 1.0):"
    )
    return await _llm_score(prompt, gateway)


async def compute_answer_relevancy(
    question: str,
    answer: str,
    gateway: LLMGateway,
) -> float:
    """Compute whether the answer is relevant to the question.

    Args:
        question: The original question.
        answer: The generated answer.
        gateway: LLM gateway for scoring.

    Returns:
        Float score between 0.0 and 1.0.
    """
    prompt = (
        f"Score how relevant the Answer is to the Question.\n"
        f"1.0 = directly and completely addresses the question.\n"
        f"0.0 = completely irrelevant.\n\n"
        f"Question: {question}\n\n"
        f"Answer: {answer}\n\n"
        f"Score (0.0 to 1.0):"
    )
    return await _llm_score(prompt, gateway)


async def compute_context_precision(
    question: str,
    contexts: list[str],
    expected_answer: str,
    gateway: LLMGateway,
) -> float:
    """Compute whether the retrieved contexts are relevant to the question.

    Args:
        question: The original question.
        contexts: List of retrieved context chunks.
        expected_answer: The ground truth answer for reference.
        gateway: LLM gateway for scoring.

    Returns:
        Float score between 0.0 and 1.0.
    """
    if not contexts:
        return 0.0

    context_text = "\n---\n".join(contexts[:5])
    prompt = (
        f"Score how relevant the Contexts are for answering the Question.\n"
        f"Use the Expected Answer as reference.\n"
        f"1.0 = all contexts are highly relevant.\n"
        f"0.0 = none are relevant.\n\n"
        f"Question: {question}\n"
        f"Expected Answer: {expected_answer}\n\n"
        f"Contexts:\n{context_text}\n\n"
        f"Score (0.0 to 1.0):"
    )
    return await _llm_score(prompt, gateway)


async def _llm_score(prompt: str, gateway: LLMGateway) -> float:
    """Use LLM-as-judge to produce a numeric score.

    Args:
        prompt: The scoring prompt.
        gateway: LLM gateway instance.

    Returns:
        Float score between 0.0 and 1.0, defaults to 0.0 on failure.
    """
    try:
        chat_model = gateway.get_chat_model(LLMTask.EVALUATION, temperature=0.0)
        response = await chat_model.ainvoke([
            SystemMessage(content=SCORE_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])
        score_text = response.content.strip()
        score = float(score_text)
        return max(0.0, min(1.0, score))
    except (ValueError, TypeError) as e:
        logger.warning(f"Failed to parse LLM score: {e}")
        return 0.0
    except Exception as e:
        logger.error(f"LLM scoring failed: {e}")
        return 0.0


def check_thresholds(scores: dict) -> list[dict]:
    """Check if scores meet minimum quality thresholds.

    Args:
        scores: Dict of metric name → score value.

    Returns:
        List of violations for any below-threshold metrics.
    """
    violations: list[dict] = []
    for metric, threshold in THRESHOLDS.items():
        score = scores.get(metric, 0.0)
        if score < threshold:
            violations.append({
                "metric": metric,
                "score": score,
                "threshold": threshold,
                "gap": round(threshold - score, 3),
            })
    return violations
