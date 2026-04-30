# ============================================
# Evaluator — RAGAS-based RAG Quality Assessment
# ============================================
"""Run evaluation of the RAG pipeline against LangFuse datasets.

Uses LangFuse v4 OTel-based instrumentation API:
- `start_as_current_observation()` context manager for trace/span creation
- `score_trace()` / `create_score()` for metric logging
- `get_dataset().run_experiment()` for dataset run linking

For each question in the dataset:
1. Run the RAG QA pipeline (search → rerank → generate answer)
2. Score the answer against ground truth using RAGAS metrics
3. Log the trace and scores back to LangFuse
"""

import logging
from datetime import datetime, timezone

from langfuse import Langfuse

from src.config import get_settings
from src.llm.gateway import LLMGateway
from src.observability.dataset_manager import _dataset_name, get_dataset
from src.observability.langfuse_client import get_langfuse_client
from src.observability.metrics import (
    compute_answer_correctness,
    compute_answer_relevancy,
    compute_context_precision,
    compute_faithfulness,
)
from src.retrieval.rag import generate_answer
from src.retrieval.reranker import rerank
from src.retrieval.search import hybrid_search

logger = logging.getLogger(__name__)


async def evaluate_dataset(
    arxiv_id: str,
    run_name: str | None = None,
    gateway: LLMGateway | None = None,
) -> dict:
    """Run full RAG evaluation for a paper's dataset.

    For each question in the LangFuse dataset:
    1. Runs hybrid search + rerank to get context chunks
    2. Generates an answer via the RAG pipeline
    3. Computes RAGAS metrics against the expected answer
    4. Logs traces and scores to LangFuse via v4 OTel API

    Args:
        arxiv_id: The ArXiv paper identifier.
        run_name: Optional name for this evaluation run.
        gateway: Optional LLM gateway instance.

    Returns:
        Dict with run metadata and aggregated scores.
    """
    if gateway is None:
        gateway = LLMGateway()

    settings = get_settings()
    client = get_langfuse_client()
    dataset_name = _dataset_name(arxiv_id)

    if run_name is None:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        run_name = f"eval-{arxiv_id}-{timestamp}"

    dataset_info = get_dataset(arxiv_id)
    items = dataset_info["items"]

    if not items:
        logger.warning(f"No items in dataset {dataset_name}")
        return {"run_name": run_name, "arxiv_id": arxiv_id,
                "dataset_name": dataset_name, "item_count": 0,
                "evaluated": 0, "scores": {}, "details": [],
                "timestamp": datetime.now(timezone.utc).isoformat()}

    logger.info(f"Starting evaluation run '{run_name}' with {len(items)} questions")

    all_scores: list[dict] = []

    for item_data in items:
        question = item_data["question"]
        expected_answer = item_data["expected_answer"]

        try:
            scores = await _evaluate_single_item(
                question=question,
                expected_answer=expected_answer,
                arxiv_id=arxiv_id,
                run_name=run_name,
                gateway=gateway,
                client=client,
                settings=settings,
            )
            all_scores.append(scores)
            logger.info(
                f"  Q: '{question[:60]}...' → "
                f"correctness={scores['answer_correctness']:.2f}"
            )
        except Exception as e:
            logger.error(f"Failed to evaluate question '{question[:60]}': {e}")
            all_scores.append({
                "question": question,
                "error": str(e),
                "answer_correctness": 0.0,
                "faithfulness": 0.0,
                "answer_relevancy": 0.0,
                "context_precision": 0.0,
            })

    aggregated = _aggregate_scores(all_scores)
    client.flush()

    result = {
        "run_name": run_name,
        "arxiv_id": arxiv_id,
        "dataset_name": dataset_name,
        "item_count": len(items),
        "evaluated": len(all_scores),
        "scores": aggregated,
        "details": all_scores,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    logger.info(
        f"Evaluation complete: {run_name} — "
        f"correctness={aggregated.get('answer_correctness', 0):.2f}, "
        f"faithfulness={aggregated.get('faithfulness', 0):.2f}"
    )
    return result


async def _evaluate_single_item(
    question: str,
    expected_answer: str,
    arxiv_id: str,
    run_name: str,
    gateway: LLMGateway,
    client: Langfuse,
    settings: object,
) -> dict:
    """Evaluate a single question against the RAG pipeline.

    Uses LangFuse v4 `start_as_current_observation` context manager
    for hierarchical tracing with automatic context propagation.

    Args:
        question: The question to ask.
        expected_answer: The ground truth answer.
        arxiv_id: Paper to search within.
        run_name: Name of the evaluation run.
        gateway: LLM gateway instance.
        client: LangFuse client instance.
        settings: Application settings.

    Returns:
        Dict with individual metric scores.
    """
    # Root span — becomes the LangFuse trace
    with client.start_as_current_observation(
        as_type="span",
        name="eval-qa",
        input={"question": question, "expected_answer": expected_answer},
        metadata={
            "arxiv_id": arxiv_id,
            "run_name": run_name,
            "eval_mode": True,
        },
    ) as root_span:

        # Step 1: Retrieve context via hybrid search
        with client.start_as_current_observation(
            as_type="span",
            name="retrieval",
            input={"query": question, "arxiv_id": arxiv_id},
        ) as retrieval_span:
            search_results = await hybrid_search(
                query=question,
                arxiv_id=arxiv_id,
                top_k=max(settings.retrieval.top_k_search, 20),
                search_type="hybrid",
                gateway=gateway,
            )
            reranked_results = await rerank(
                query=question,
                results=search_results,
                top_k=settings.retrieval.top_k_rerank,
            )
            contexts = [r.chunk_text for r in reranked_results]
            retrieval_span.update(
                output={"num_results": len(reranked_results)}
            )

        # Step 2: Generate answer via RAG
        with client.start_as_current_observation(
            as_type="generation",
            name="rag-generation",
            input={"query": question, "num_contexts": len(contexts)},
        ) as generation_span:
            qa_response = await generate_answer(
                query=question,
                sources=reranked_results,
                gateway=gateway,
            )
            generated_answer = qa_response.answer
            generation_span.update(
                output={"answer": generated_answer[:500]},
                metadata={"answer_length": len(generated_answer)},
            )

        # Step 3: Compute RAGAS metrics
        with client.start_as_current_observation(
            as_type="span",
            name="scoring",
            input={
                "generated_answer_length": len(generated_answer),
                "expected_answer_length": len(expected_answer),
                "num_contexts": len(contexts),
            },
        ) as scoring_span:
            correctness = await compute_answer_correctness(
                generated=generated_answer,
                expected=expected_answer,
                gateway=gateway,
            )
            faithfulness_score = await compute_faithfulness(
                answer=generated_answer,
                contexts=contexts,
                gateway=gateway,
            )
            relevancy = await compute_answer_relevancy(
                question=question,
                answer=generated_answer,
                gateway=gateway,
            )
            ctx_precision = await compute_context_precision(
                question=question,
                contexts=contexts,
                expected_answer=expected_answer,
                gateway=gateway,
            )

            metric_scores = {
                "answer_correctness": correctness,
                "faithfulness": faithfulness_score,
                "answer_relevancy": relevancy,
                "context_precision": ctx_precision,
            }
            scoring_span.update(output=metric_scores)

        # Step 4: Log scores to LangFuse trace via v4 API
        for metric_name, metric_value in metric_scores.items():
            root_span.score_trace(
                name=metric_name,
                value=metric_value,
                data_type="NUMERIC",
                comment=f"RAGAS {metric_name} for {arxiv_id}",
            )

        # Update root span with final output
        scores = {
            "question": question,
            "generated_answer": generated_answer,
            "expected_answer": expected_answer,
            **metric_scores,
            "num_contexts": len(contexts),
        }
        root_span.update(
            output={"answer": generated_answer, "scores": metric_scores}
        )

    return scores


def _aggregate_scores(all_scores: list[dict]) -> dict:
    """Aggregate individual scores into averages.

    Args:
        all_scores: List of score dicts from individual evaluations.

    Returns:
        Dict with averaged metrics.
    """
    if not all_scores:
        return {
            "answer_correctness": 0.0,
            "faithfulness": 0.0,
            "answer_relevancy": 0.0,
            "context_precision": 0.0,
        }

    metrics = ["answer_correctness", "faithfulness", "answer_relevancy", "context_precision"]
    aggregated: dict[str, float] = {}

    for metric in metrics:
        values = [s[metric] for s in all_scores if metric in s]
        aggregated[metric] = round(sum(values) / len(values), 3) if values else 0.0

    return aggregated
