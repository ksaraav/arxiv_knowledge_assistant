"""
ArXiv Knowledge Assistant — CLI Entry Point.
For the API server, run: uvicorn src.main:app --reload
"""


def main():
    print("🔬 ArXiv Knowledge Assistant")
    print("=" * 40)
    print()
    print("Commands:")
    print("  make infra-up      → Start infrastructure")
    print("  make infra-verify  → Check service health")
    print("  make api-dev       → Start FastAPI server")
    print("  make ollama-pull   → Pull Ollama models")
    print()
    print("API will be available at: http://localhost:8000")
    print("Airflow UI:               http://localhost:8080")
    print("OpenSearch Dashboards:    http://localhost:5601")
    print("LangFuse UI:              http://localhost:3000")


if __name__ == "__main__":
    main()
