# ============================================
# Custom Airflow Image — with project dependencies
# ============================================
# Extends the official Airflow image with Python packages
# needed by our DAG tasks (PDF processing, LLM, DB, etc.)

FROM apache/airflow:2.10.5-python3.12

# Install project dependencies using Airflow's constraints to avoid conflicts
COPY requirements-airflow.txt /tmp/requirements-airflow.txt
RUN pip install --no-cache-dir \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.12.txt" \
    -r /tmp/requirements-airflow.txt
