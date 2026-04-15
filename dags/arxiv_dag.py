# ============================================
# ArXiv Paper Processing DAG — Placeholder
# Full implementation in Phase 1
# ============================================

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.models.param import Param


default_args = {
    "owner": "arxiv-assistant",
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
}


def task_placeholder(**context):
    """Placeholder task — will be implemented in Phase 1."""
    arxiv_id = context["params"].get("arxiv_id", "unknown")
    print(f"📋 Placeholder task for paper: {arxiv_id}")
    print("   Full pipeline will be implemented in Phase 1.")


with DAG(
    dag_id="arxiv_paper_processor",
    default_args=default_args,
    description="Process ArXiv papers: download, extract, analyze, index",
    schedule=None,
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["arxiv", "knowledge-assistant"],
    params={
        "arxiv_id": Param(
            default="1706.03762",
            type="string",
            description="ArXiv paper ID or URL",
        ),
        "force": Param(
            default=False,
            type="boolean",
            description="Force reprocessing (ignore cache)",
        ),
    },
) as dag:

    placeholder = PythonOperator(
        task_id="placeholder",
        python_callable=task_placeholder,
    )
