# ============================================
# Eval API — Dataset Management & Evaluation
# ============================================
"""API endpoints for managing evaluation datasets and triggering runs."""

import logging

import httpx
from fastapi import APIRouter, HTTPException

from src.api.v1.schemas.eval import (
    DatasetAddItemsRequest,
    DatasetCreateRequest,
    DatasetGenerateRequest,
    DatasetGenerateResponse,
    DatasetGenerateStatusResponse,
    DatasetResponse,
    EvalRunResponse,
    EvalRunStatusResponse,
    EvalTriggerRequest,
)
from src.config import get_settings
from src.observability import dataset_manager
from src.observability.dataset_generator import GenerationStrategy

logger = logging.getLogger(__name__)

eval_router = APIRouter(prefix="/eval", tags=["evaluation"])


@eval_router.post("/datasets", response_model=dict)
async def create_dataset(request: DatasetCreateRequest) -> dict:
    """Create a new evaluation dataset for a paper.

    Args:
        request: Dataset creation request with arxiv_id and optional items.

    Returns:
        Dict with created dataset metadata.
    """
    try:
        result = await dataset_manager.create_dataset(
            arxiv_id=request.arxiv_id,
            description=request.description,
        )

        if request.items:
            items = [item.model_dump() for item in request.items]
            dataset_manager.add_items(
                arxiv_id=request.arxiv_id,
                items=items,
            )
            result["items_added"] = len(items)

        return {"data": result, "error": None}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Failed to create dataset: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@eval_router.post("/datasets/{arxiv_id}/items", response_model=dict)
async def add_dataset_items(
    arxiv_id: str,
    request: DatasetAddItemsRequest,
) -> dict:
    """Add question/answer items to an existing dataset.

    Args:
        arxiv_id: The ArXiv paper identifier.
        request: Items to add.

    Returns:
        Dict with created item metadata.
    """
    try:
        items = [item.model_dump() for item in request.items]
        created = dataset_manager.add_items(arxiv_id=arxiv_id, items=items)
        return {"data": {"items_added": len(created), "items": created}, "error": None}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Failed to add items: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@eval_router.get("/datasets/{arxiv_id}", response_model=dict)
async def get_dataset(arxiv_id: str) -> dict:
    """Get an evaluation dataset and its items.

    Args:
        arxiv_id: The ArXiv paper identifier.

    Returns:
        Dict with dataset metadata and items.
    """
    try:
        result = dataset_manager.get_dataset(arxiv_id=arxiv_id)
        return {"data": result, "error": None}
    except Exception as e:
        logger.error(f"Failed to get dataset: {e}")
        raise HTTPException(status_code=404, detail=f"Dataset not found: {arxiv_id}")


@eval_router.get("/datasets", response_model=dict)
async def list_datasets() -> dict:
    """List all evaluation datasets.

    Returns:
        Dict with list of dataset summaries.
    """
    try:
        datasets = dataset_manager.list_datasets()
        return {"data": {"datasets": datasets, "count": len(datasets)}, "error": None}
    except Exception as e:
        logger.error(f"Failed to list datasets: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@eval_router.delete("/datasets/{arxiv_id}", response_model=dict)
async def delete_dataset(arxiv_id: str) -> dict:
    """Delete an evaluation dataset.

    Args:
        arxiv_id: The ArXiv paper identifier.

    Returns:
        Dict confirming deletion.
    """
    try:
        dataset_manager.delete_dataset(arxiv_id=arxiv_id)
        return {"data": {"deleted": True, "arxiv_id": arxiv_id}, "error": None}
    except Exception as e:
        logger.error(f"Failed to delete dataset: {e}")
        raise HTTPException(status_code=404, detail=f"Dataset not found: {arxiv_id}")


@eval_router.post("/datasets/generate", response_model=dict, status_code=202)
async def generate_eval_dataset(request: DatasetGenerateRequest) -> dict:
    """Trigger async generation of an evaluation dataset via Airflow DAG.

    Validates the generation strategy and triggers the
    `generate_eval_dataset` Airflow DAG. Returns immediately with
    a DAG run ID for status polling.

    Args:
        request: Generation request with arxiv_id, strategy, count.

    Returns:
        Dict with dag_run_id and status for polling.
    """
    try:
        strategy = GenerationStrategy(request.strategy)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Invalid strategy '{request.strategy}'. "
                f"Choose from: {[s.value for s in GenerationStrategy]}"
            ),
        )

    dag_run_id = await _trigger_generate_dag(
        arxiv_id=request.arxiv_id,
        strategy=strategy.value,
        variant=request.variant,
        num_questions=request.num_questions,
    )

    if dag_run_id is None:
        raise HTTPException(
            status_code=500,
            detail="Failed to trigger dataset generation DAG. Check Airflow status.",
        )

    return {
        "data": {
            "dag_run_id": dag_run_id,
            "arxiv_id": request.arxiv_id,
            "strategy": strategy.value,
            "variant": request.variant,
            "num_questions": request.num_questions,
            "status": "queued",
            "message": (
                f"Dataset generation triggered. "
                f"Poll GET /eval/datasets/generate/{dag_run_id}/status for progress."
            ),
        },
        "error": None,
    }


@eval_router.get("/datasets/generate/{dag_run_id}/status", response_model=dict)
async def get_generation_status(dag_run_id: str) -> dict:
    """Poll the status of a dataset generation DAG run.

    Args:
        dag_run_id: The Airflow DAG run ID returned from the trigger.

    Returns:
        Dict with current DAG run status and task states.
    """
    settings = get_settings()
    dag_id = "generate_eval_dataset"
    url = f"{settings.airflow.api_url}/dags/{dag_id}/dagRuns/{dag_run_id}"

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                url,
                auth=(settings.airflow.username, settings.airflow.password),
            )

            if response.status_code != 200:
                raise HTTPException(
                    status_code=404,
                    detail=f"DAG run '{dag_run_id}' not found",
                )

            run_data = response.json()
            state = run_data.get("state", "unknown")

            # Fetch individual task instances for progress
            tasks_url = (
                f"{settings.airflow.api_url}/dags/{dag_id}"
                f"/dagRuns/{dag_run_id}/taskInstances"
            )
            tasks_response = await client.get(
                tasks_url,
                auth=(settings.airflow.username, settings.airflow.password),
            )

            task_states: dict[str, str] = {}
            current_task: str | None = None
            if tasks_response.status_code == 200:
                tasks_data = tasks_response.json()
                for task in tasks_data.get("task_instances", []):
                    task_id = task.get("task_id", "")
                    task_state = task.get("state", "")
                    task_states[task_id] = task_state
                    if task_state == "running":
                        current_task = task_id

            # If DAG succeeded, try to get the result from XCom
            result_data: dict | None = None
            if state == "success":
                xcom_url = (
                    f"{settings.airflow.api_url}/dags/{dag_id}"
                    f"/dagRuns/{dag_run_id}/taskInstances/add_items"
                    f"/xcomEntries/result"
                )
                xcom_response = await client.get(
                    xcom_url,
                    auth=(settings.airflow.username, settings.airflow.password),
                )
                if xcom_response.status_code == 200:
                    xcom_data = xcom_response.json()
                    result_data = xcom_data.get("value")

            return {
                "data": {
                    "dag_run_id": dag_run_id,
                    "state": state,
                    "current_task": current_task,
                    "task_states": task_states,
                    "result": result_data,
                },
                "error": None,
            }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get generation status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@eval_router.post("/run", response_model=dict, status_code=202)
async def run_evaluation(request: EvalTriggerRequest) -> dict:
    """Trigger an async evaluation run via Airflow DAG.

    Validates the dataset exists, then triggers the `run_eval` Airflow
    DAG. Returns immediately with a DAG run ID for status polling.

    Args:
        request: Evaluation trigger request with arxiv_id.

    Returns:
        Dict with dag_run_id and status for polling.
    """
    dag_run_id = await _trigger_eval_dag(
        arxiv_id=request.arxiv_id,
        run_name=request.run_name,
        max_questions=request.max_questions,
    )

    if dag_run_id is None:
        raise HTTPException(
            status_code=500,
            detail="Failed to trigger evaluation DAG. Check Airflow status.",
        )

    return {
        "data": {
            "dag_run_id": dag_run_id,
            "arxiv_id": request.arxiv_id,
            "run_name": request.run_name,
            "status": "queued",
            "message": (
                f"Evaluation run triggered. "
                f"Poll GET /eval/run/{dag_run_id}/status for progress."
            ),
        },
        "error": None,
    }


@eval_router.get("/run/{dag_run_id}/status", response_model=dict)
async def get_eval_run_status(dag_run_id: str) -> dict:
    """Poll the status of an evaluation DAG run.

    Args:
        dag_run_id: The Airflow DAG run ID returned from the trigger.

    Returns:
        Dict with current DAG run status, task states, and results.
    """
    settings = get_settings()
    dag_id = "run_eval"
    url = f"{settings.airflow.api_url}/dags/{dag_id}/dagRuns/{dag_run_id}"

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(
                url,
                auth=(settings.airflow.username, settings.airflow.password),
            )

            if response.status_code != 200:
                raise HTTPException(
                    status_code=404,
                    detail=f"Evaluation run '{dag_run_id}' not found",
                )

            run_data = response.json()
            state = run_data.get("state", "unknown")

            # Fetch individual task instances for progress
            tasks_url = (
                f"{settings.airflow.api_url}/dags/{dag_id}"
                f"/dagRuns/{dag_run_id}/taskInstances"
            )
            tasks_response = await client.get(
                tasks_url,
                auth=(settings.airflow.username, settings.airflow.password),
            )

            task_states: dict[str, str] = {}
            current_task: str | None = None
            if tasks_response.status_code == 200:
                tasks_data = tasks_response.json()
                for task in tasks_data.get("task_instances", []):
                    task_id = task.get("task_id", "")
                    task_state = task.get("state", "")
                    task_states[task_id] = task_state
                    if task_state == "running":
                        current_task = task_id

            # If DAG succeeded, get the result from XCom
            result_data: dict | None = None
            if state == "success":
                xcom_url = (
                    f"{settings.airflow.api_url}/dags/{dag_id}"
                    f"/dagRuns/{dag_run_id}/taskInstances/aggregate_results"
                    f"/xcomEntries/result"
                )
                xcom_response = await client.get(
                    xcom_url,
                    auth=(settings.airflow.username, settings.airflow.password),
                )
                if xcom_response.status_code == 200:
                    xcom_data = xcom_response.json()
                    result_data = xcom_data.get("value")

            return {
                "data": {
                    "dag_run_id": dag_run_id,
                    "state": state,
                    "current_task": current_task,
                    "task_states": task_states,
                    "result": result_data,
                },
                "error": None,
            }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get evaluation run status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================
# Internal Helpers
# ============================================


async def _trigger_generate_dag(
    arxiv_id: str,
    strategy: str,
    variant: str,
    num_questions: int,
) -> str | None:
    """Trigger the generate_eval_dataset Airflow DAG.

    Args:
        arxiv_id: The ArXiv paper identifier.
        strategy: Generation strategy name.
        variant: Dataset variant name.
        num_questions: Number of Q&A pairs to generate.

    Returns:
        Airflow DAG run ID, or None if trigger failed.
    """
    settings = get_settings()
    dag_id = "generate_eval_dataset"
    url = f"{settings.airflow.api_url}/dags/{dag_id}/dagRuns"

    conf = {
        "arxiv_id": arxiv_id,
        "strategy": strategy,
        "variant": variant,
        "num_questions": num_questions,
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                url,
                json={"conf": conf},
                auth=(settings.airflow.username, settings.airflow.password),
                headers={"Content-Type": "application/json"},
            )

            if response.status_code in (200, 201):
                data = response.json()
                run_id = data.get("dag_run_id", "")
                logger.info(
                    f"Triggered DAG {dag_id}: run_id={run_id}, "
                    f"arxiv_id={arxiv_id}, strategy={strategy}"
                )
                return run_id
            else:
                logger.error(
                    f"Failed to trigger DAG {dag_id}: "
                    f"{response.status_code} {response.text}"
                )
                return None
    except Exception as e:
        logger.error(f"Failed to trigger DAG {dag_id}: {e}")
        return None


async def _trigger_eval_dag(
    arxiv_id: str,
    run_name: str | None,
    max_questions: int,
) -> str | None:
    """Trigger the run_eval Airflow DAG.

    Args:
        arxiv_id: The ArXiv paper identifier.
        run_name: Optional custom evaluation run name.
        max_questions: Max questions to evaluate (0 = all).

    Returns:
        Airflow DAG run ID, or None if trigger failed.
    """
    settings = get_settings()
    dag_id = "run_eval"
    url = f"{settings.airflow.api_url}/dags/{dag_id}/dagRuns"

    conf = {
        "arxiv_id": arxiv_id,
        "run_name": run_name or "",
        "max_questions": max_questions,
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                url,
                json={"conf": conf},
                auth=(settings.airflow.username, settings.airflow.password),
                headers={"Content-Type": "application/json"},
            )

            if response.status_code in (200, 201):
                data = response.json()
                run_id = data.get("dag_run_id", "")
                logger.info(
                    f"Triggered DAG {dag_id}: run_id={run_id}, "
                    f"arxiv_id={arxiv_id}"
                )
                return run_id
            else:
                logger.error(
                    f"Failed to trigger DAG {dag_id}: "
                    f"{response.status_code} {response.text}"
                )
                return None
    except Exception as e:
        logger.error(f"Failed to trigger DAG {dag_id}: {e}")
        return None
