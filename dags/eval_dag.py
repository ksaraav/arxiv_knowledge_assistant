# ============================================
# Evaluation Scheduler DAG — Daily Quality Monitoring
# ============================================
"""Airflow DAG for scheduled RAG quality evaluation.

Runs daily at 02:00 UTC:
1. Discover all evaluation datasets in LangFuse
2. Trigger a `run_eval` DAG run per dataset
3. Collect and report results, flag threshold violations

This DAG contains NO evaluation logic — it delegates entirely
to the `run_eval` DAG, ensuring a single evaluation codepath.
"""

import logging
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

logger = logging.getLogger(__name__)

default_args = {
    "owner": "arxiv-assistant",
    "depends_on_past": False,
    "email_on_failure": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
}


# ============================================
# Task Functions
# ============================================


def discover_datasets(**context: dict) -> None:
    """Discover all evaluation datasets in LangFuse.

    Pushes list of arxiv_ids to XCom for downstream trigger tasks.
    """
    import sys
    sys.path.insert(0, "/opt/airflow")

    from src.observability.dataset_manager import list_datasets

    datasets = list_datasets()
    arxiv_ids = [ds["arxiv_id"] for ds in datasets if ds.get("item_count", 0) > 0]

    logger.info(f"Discovered {len(arxiv_ids)} evaluation datasets: {arxiv_ids}")
    context["ti"].xcom_push(key="arxiv_ids", value=arxiv_ids)
    context["ti"].xcom_push(key="dataset_count", value=len(arxiv_ids))


def trigger_eval_runs(**context: dict) -> None:
    """Trigger a run_eval DAG run for each discovered dataset.

    Uses the Airflow API to trigger DAG runs programmatically,
    since we need to dynamically create N triggers based on
    discovered datasets.

    Pushes triggered run IDs to XCom for reporting.
    """
    import requests
    from airflow.configuration import conf as airflow_conf

    arxiv_ids = context["ti"].xcom_pull(
        task_ids="discover_datasets", key="arxiv_ids"
    )

    if not arxiv_ids:
        logger.info("No datasets to evaluate")
        context["ti"].xcom_push(key="triggered_runs", value={})
        return

    # Build Airflow API URL from config
    base_url = airflow_conf.get(
        "webserver", "base_url", fallback="http://localhost:8080"
    )
    api_url = f"{base_url}/api/v1"
    username = "admin"
    password = "admin"

    triggered_runs: dict[str, str] = {}
    dag_run_date = datetime.now().strftime("%Y%m%d-%H%M%S")

    for arxiv_id in arxiv_ids:
        run_id = f"scheduled-eval-{arxiv_id}-{dag_run_date}"
        dag_conf = {
            "arxiv_id": arxiv_id,
            "run_name": run_id,
            "max_questions": 0,  # Evaluate all
        }

        try:
            response = requests.post(
                f"{api_url}/dags/run_eval/dagRuns",
                json={"conf": dag_conf, "dag_run_id": run_id},
                auth=(username, password),
                headers={"Content-Type": "application/json"},
                timeout=30,
            )

            if response.status_code in (200, 201):
                triggered_runs[arxiv_id] = run_id
                logger.info(f"Triggered run_eval for {arxiv_id}: {run_id}")
            elif response.status_code == 409:
                # DAG run already exists (idempotent)
                triggered_runs[arxiv_id] = run_id
                logger.info(f"Run already exists for {arxiv_id}: {run_id}")
            else:
                logger.error(
                    f"Failed to trigger run_eval for {arxiv_id}: "
                    f"{response.status_code} {response.text}"
                )
        except Exception as e:
            logger.error(f"Failed to trigger run_eval for {arxiv_id}: {e}")

    context["ti"].xcom_push(key="triggered_runs", value=triggered_runs)
    logger.info(
        f"Triggered {len(triggered_runs)}/{len(arxiv_ids)} evaluation runs"
    )


def report_scheduled_results(**context: dict) -> None:
    """Report which evaluation runs were triggered.

    Logs the triggered runs for audit trail. Individual run results
    are tracked in each run_eval DAG run and in LangFuse.
    """
    triggered_runs = context["ti"].xcom_pull(
        task_ids="trigger_eval_runs", key="triggered_runs"
    )
    dataset_count = context["ti"].xcom_pull(
        task_ids="discover_datasets", key="dataset_count"
    )

    if not triggered_runs:
        logger.info("No evaluation runs were triggered")
        return

    logger.info(
        f"Scheduled evaluation summary: "
        f"{len(triggered_runs)}/{dataset_count} datasets triggered"
    )
    for arxiv_id, run_id in triggered_runs.items():
        logger.info(f"  [{arxiv_id}] → run_eval DAG run: {run_id}")


# ============================================
# DAG Definition
# ============================================

with DAG(
    dag_id="eval_rag_quality",
    default_args=default_args,
    description=(
        "Scheduled RAG quality monitoring — discovers datasets and "
        "triggers run_eval DAG per dataset"
    ),
    schedule_interval="0 2 * * *",  # Daily at 02:00 UTC
    start_date=datetime(2025, 1, 1),
    catchup=False,
    tags=["evaluation", "observability", "scheduled"],
) as dag:

    t_discover = PythonOperator(
        task_id="discover_datasets",
        python_callable=discover_datasets,
    )

    t_trigger = PythonOperator(
        task_id="trigger_eval_runs",
        python_callable=trigger_eval_runs,
        execution_timeout=timedelta(minutes=5),
    )

    t_report = PythonOperator(
        task_id="report_scheduled_results",
        python_callable=report_scheduled_results,
    )

    t_discover >> t_trigger >> t_report
