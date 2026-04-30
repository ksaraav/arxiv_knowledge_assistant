# ============================================
# Run Evaluation DAG — RAGAS-based RAG Assessment
# ============================================
"""Airflow DAG for running evaluation of the RAG pipeline.

Triggered on-demand via API (POST /eval/run).
Each task is independently retryable, so an LLM failure only
requires re-running from the failed task — not the whole pipeline.

Tasks:
1. validate_inputs — Verify dataset exists in LangFuse, check item count
2. fetch_dataset_items — Pull all Q&A items from LangFuse, push to XCom
3. run_evaluations — Loop through items: retrieval → RAG → score
4. aggregate_results — Compute averages, check thresholds, build summary
5. log_to_langfuse — Write traces + scores back to LangFuse
"""

import asyncio
import logging
import sys
from datetime import datetime, timedelta, timezone

from airflow import DAG
from airflow.models.param import Param
from airflow.operators.python import PythonOperator

# Add project root to path for imports
sys.path.insert(0, "/opt/airflow")

logger = logging.getLogger(__name__)

default_args = {
    "owner": "arxiv-assistant",
    "depends_on_past": False,
    "email_on_failure": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=2),
}


# ============================================
# Task Functions
# ============================================


def validate_inputs(**context: dict) -> None:
    """Validate that the dataset exists and has items.

    Reads arxiv_id from DAG run conf and checks LangFuse dataset.
    Pushes run config to XCom for downstream tasks.

    Raises:
        ValueError: If arxiv_id is missing.
        RuntimeError: If dataset not found or empty.
    """
    from src.observability.dataset_manager import get_dataset

    conf = context["dag_run"].conf or {}
    arxiv_id = conf.get("arxiv_id", context["params"].get("arxiv_id"))
    run_name = conf.get("run_name", context["params"].get("run_name"))
    max_questions = conf.get("max_questions", context["params"].get("max_questions"))

    if not arxiv_id:
        raise ValueError("arxiv_id is required")

    # Generate run name if not provided
    if not run_name:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        run_name = f"eval-{arxiv_id}-{timestamp}"

    # Verify dataset exists in LangFuse
    dataset_info = get_dataset(arxiv_id)
    item_count = len(dataset_info.get("items", []))

    if item_count == 0:
        raise RuntimeError(
            f"Dataset for {arxiv_id} has no items. "
            f"Generate a dataset first via POST /eval/datasets/generate."
        )

    logger.info(
        f"Validated dataset for {arxiv_id}: {item_count} items, "
        f"run_name={run_name}"
    )

    context["ti"].xcom_push(key="arxiv_id", value=arxiv_id)
    context["ti"].xcom_push(key="run_name", value=run_name)
    context["ti"].xcom_push(key="max_questions", value=max_questions)
    context["ti"].xcom_push(key="dataset_name", value=dataset_info["name"])
    context["ti"].xcom_push(key="total_items", value=item_count)


def fetch_dataset_items(**context: dict) -> None:
    """Fetch all Q&A items from the LangFuse dataset.

    Retrieves dataset items and optionally limits to max_questions.
    Pushes items list to XCom.
    """
    from src.observability.dataset_manager import get_dataset

    arxiv_id = context["ti"].xcom_pull(
        task_ids="validate_inputs", key="arxiv_id"
    )
    max_questions = context["ti"].xcom_pull(
        task_ids="validate_inputs", key="max_questions"
    )

    dataset_info = get_dataset(arxiv_id)
    items = dataset_info.get("items", [])

    # Limit items if max_questions is set
    if max_questions and max_questions > 0:
        items = items[:max_questions]

    logger.info(f"Fetched {len(items)} items for evaluation")
    context["ti"].xcom_push(key="items", value=items)


def run_evaluations(**context: dict) -> None:
    """Run RAG evaluation for each dataset item.

    For each question:
    1. Hybrid search + rerank to get context chunks
    2. Generate answer via RAG pipeline
    3. Compute RAGAS metrics (correctness, faithfulness, relevancy, precision)

    Pushes per-item results to XCom. On retry, previously evaluated
    items are re-evaluated (idempotent — LLM scoring is non-deterministic anyway).
    """
    arxiv_id = context["ti"].xcom_pull(
        task_ids="validate_inputs", key="arxiv_id"
    )
    run_name = context["ti"].xcom_pull(
        task_ids="validate_inputs", key="run_name"
    )
    items = context["ti"].xcom_pull(
        task_ids="fetch_dataset_items", key="items"
    )

    all_scores = asyncio.run(
        _evaluate_all_items(
            items=items,
            arxiv_id=arxiv_id,
            run_name=run_name,
        )
    )

    context["ti"].xcom_push(key="all_scores", value=all_scores)

    evaluated = len([s for s in all_scores if "error" not in s])
    errored = len([s for s in all_scores if "error" in s])
    logger.info(
        f"Evaluation complete: {evaluated} succeeded, {errored} failed "
        f"out of {len(items)} items"
    )


async def _evaluate_all_items(
    items: list[dict],
    arxiv_id: str,
    run_name: str,
) -> list[dict]:
    """Evaluate all items sequentially using async RAG pipeline.

    Args:
        items: List of Q&A item dicts with 'question' and 'expected_answer'.
        arxiv_id: Paper to search within.
        run_name: Name of the evaluation run.

    Returns:
        List of score dicts per item.
    """
    from src.config import get_settings
    from src.llm.gateway import LLMGateway
    from src.observability.langfuse_client import get_langfuse_client
    from src.observability.evaluator import _evaluate_single_item

    gateway = LLMGateway()
    client = get_langfuse_client()
    settings = get_settings()

    all_scores: list[dict] = []

    for i, item_data in enumerate(items):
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
                f"  [{i + 1}/{len(items)}] Q: '{question[:60]}...' → "
                f"correctness={scores.get('answer_correctness', 0):.2f}"
            )
        except Exception as e:
            logger.error(
                f"  [{i + 1}/{len(items)}] Failed: '{question[:60]}': {e}"
            )
            all_scores.append({
                "question": question,
                "error": str(e),
                "answer_correctness": 0.0,
                "faithfulness": 0.0,
                "answer_relevancy": 0.0,
                "context_precision": 0.0,
            })

    # Flush any pending LangFuse events
    client.flush()

    return all_scores


def aggregate_results(**context: dict) -> None:
    """Aggregate per-item scores into averages and check thresholds.

    Computes mean metrics across all evaluated items and checks
    against quality thresholds defined in metrics.py.

    Pushes aggregated result dict to XCom.
    """
    from src.observability.evaluator import _aggregate_scores
    from src.observability.metrics import THRESHOLDS, check_thresholds

    arxiv_id = context["ti"].xcom_pull(
        task_ids="validate_inputs", key="arxiv_id"
    )
    run_name = context["ti"].xcom_pull(
        task_ids="validate_inputs", key="run_name"
    )
    dataset_name = context["ti"].xcom_pull(
        task_ids="validate_inputs", key="dataset_name"
    )
    total_items = context["ti"].xcom_pull(
        task_ids="validate_inputs", key="total_items"
    )
    all_scores = context["ti"].xcom_pull(
        task_ids="run_evaluations", key="all_scores"
    )

    aggregated = _aggregate_scores(all_scores)
    violations = check_thresholds(aggregated)

    result = {
        "run_name": run_name,
        "arxiv_id": arxiv_id,
        "dataset_name": dataset_name,
        "item_count": total_items,
        "evaluated": len(all_scores),
        "succeeded": len([s for s in all_scores if "error" not in s]),
        "failed": len([s for s in all_scores if "error" in s]),
        "scores": aggregated,
        "thresholds": THRESHOLDS,
        "violations": violations,
        "details": all_scores,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    context["ti"].xcom_push(key="result", value=result)

    logger.info(
        f"Aggregated scores for '{run_name}': "
        f"correctness={aggregated.get('answer_correctness', 0):.3f}, "
        f"faithfulness={aggregated.get('faithfulness', 0):.3f}, "
        f"relevancy={aggregated.get('answer_relevancy', 0):.3f}, "
        f"ctx_precision={aggregated.get('context_precision', 0):.3f}"
    )
    if violations:
        logger.warning(f"Threshold violations: {violations}")


def log_to_langfuse(**context: dict) -> None:
    """Write evaluation summary trace to LangFuse.

    Creates a top-level trace with the aggregated evaluation results
    so the run is visible in the LangFuse dashboard.
    """
    from src.observability.langfuse_client import get_langfuse_client

    result = context["ti"].xcom_pull(
        task_ids="aggregate_results", key="result"
    )

    client = get_langfuse_client()

    # Create a summary trace for the evaluation run
    with client.start_as_current_observation(
        as_type="span",
        name=f"eval-run-{result['run_name']}",
        input={
            "arxiv_id": result["arxiv_id"],
            "dataset_name": result["dataset_name"],
            "item_count": result["item_count"],
        },
        metadata={
            "run_name": result["run_name"],
            "evaluated": result["evaluated"],
            "succeeded": result["succeeded"],
            "failed": result["failed"],
            "violations": result.get("violations", []),
        },
    ) as root_span:
        # Log aggregated scores as trace-level scores
        for metric_name, metric_value in result["scores"].items():
            root_span.score_trace(
                name=f"avg_{metric_name}",
                value=metric_value,
                data_type="NUMERIC",
                comment=(
                    f"Average {metric_name} over {result['evaluated']} items "
                    f"for {result['arxiv_id']}"
                ),
            )

        root_span.update(
            output={
                "scores": result["scores"],
                "thresholds": result.get("thresholds", {}),
                "violations": result.get("violations", []),
            }
        )

    client.flush()
    logger.info(
        f"Logged evaluation summary to LangFuse: {result['run_name']}"
    )


# ============================================
# DAG Definition
# ============================================

with DAG(
    dag_id="run_eval",
    default_args=default_args,
    description="Run RAGAS evaluation of the RAG pipeline against a LangFuse dataset",
    schedule_interval=None,  # On-demand only — triggered via API
    start_date=datetime(2025, 1, 1),
    catchup=False,
    tags=["evaluation", "observability", "ragas"],
    params={
        "arxiv_id": Param(
            default="",
            type="string",
            description="ArXiv paper identifier (e.g., 1706.03762)",
        ),
        "run_name": Param(
            default="",
            type="string",
            description="Optional custom evaluation run name",
        ),
        "max_questions": Param(
            default=0,
            type="integer",
            description="Max questions to evaluate (0 = all)",
        ),
    },
    render_template_as_native_obj=True,
) as dag:

    t_validate = PythonOperator(
        task_id="validate_inputs",
        python_callable=validate_inputs,
    )

    t_fetch = PythonOperator(
        task_id="fetch_dataset_items",
        python_callable=fetch_dataset_items,
        execution_timeout=timedelta(minutes=2),
    )

    t_evaluate = PythonOperator(
        task_id="run_evaluations",
        python_callable=run_evaluations,
        retries=2,
        retry_delay=timedelta(minutes=1),
        execution_timeout=timedelta(minutes=60),
    )

    t_aggregate = PythonOperator(
        task_id="aggregate_results",
        python_callable=aggregate_results,
    )

    t_log = PythonOperator(
        task_id="log_to_langfuse",
        python_callable=log_to_langfuse,
        retries=2,
        retry_delay=timedelta(seconds=30),
    )

    t_validate >> t_fetch >> t_evaluate >> t_aggregate >> t_log
