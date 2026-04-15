-- ============================================
-- Init script: Creates databases for all services
-- Runs automatically on first Postgres startup
-- ============================================

-- Database for Airflow metadata
SELECT 'CREATE DATABASE airflow'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'airflow')\gexec

-- Database for LangFuse observability
SELECT 'CREATE DATABASE langfuse'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'langfuse')\gexec

-- Grant privileges
GRANT ALL PRIVILEGES ON DATABASE airflow TO arxiv_admin;
GRANT ALL PRIVILEGES ON DATABASE langfuse TO arxiv_admin;
GRANT ALL PRIVILEGES ON DATABASE arxiv_knowledge TO arxiv_admin;
