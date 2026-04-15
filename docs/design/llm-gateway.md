# LLM Gateway Design — ArXiv Knowledge Assistant

## Overview
Multi-vendor LLM abstraction layer (`src/llm/gateway.py`) that routes requests to the correct provider based on task type. Each task (RAG QA, Vision, Planning, Embedding) can use a different model/provider.

## Architecture
```
┌─────────────────────────────────────────────────┐
│                 LLM Gateway                      │
│                                                  │
│  Task Routing:                                   │
│    RAG_QA    → azure_openai / gpt-4o-mini       │
│    VISION    → azure_openai / gpt-4o            │
│    PLANNING  → azure_openai / gpt-4o            │
│    EMBEDDING → azure_openai / text-embedding-3-small │
│                                                  │
│  Fallback Chain:                                 │
│    azure_openai → anthropic → ollama            │
│                                                  │
│  Providers:                                      │
│    ┌──────────────┐  ┌────────────┐  ┌────────┐│
│    │ AzureOpenAI  │  │ Anthropic  │  │ Ollama ││
│    │ (primary)    │  │ (fallback) │  │ (local) ││
│    └──────────────┘  └────────────┘  └────────┘│
└─────────────────────────────────────────────────┘
```

## Task → Model Configuration (.env)
```bash
# Per-task model assignment
RAG_QA_MODEL=gpt-4o-mini
RAG_QA_PROVIDER=azure_openai

VISION_MODEL=gpt-4o
VISION_PROVIDER=azure_openai

PLANNING_MODEL=gpt-4o
PLANNING_PROVIDER=azure_openai

EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_PROVIDER=azure_openai
EMBEDDING_DIMENSIONS=1536

RERANKER_MODEL=BAAI/bge-reranker-v2-m3
```

## Usage Pattern
```python
from src.llm.gateway import LLMGateway, LLMTask

gateway = LLMGateway()

# Get a chat model for RAG QA
chat_model = gateway.get_chat_model(LLMTask.RAG_QA)
response = await chat_model.ainvoke(messages)

# Get embedding model
embed_model = gateway.get_embedding_model()
vectors = await embed_model.aembed_documents(texts)

# With fallback — tries configured provider, then fallback chain
chat_model = gateway.get_chat_model(LLMTask.PLANNING, with_fallback=True)
```

## Provider Details

### Azure OpenAI (Primary)
- Requires: `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT`
- Chat: `AzureChatOpenAI` from langchain_openai
- Embedding: `AzureOpenAIEmbeddings` from langchain_openai
- Best for: Production use, reliable, fast

### Anthropic (Fallback)
- Requires: `ANTHROPIC_API_KEY`
- Chat: `ChatAnthropic` from langchain_anthropic
- Embedding: Not supported (Anthropic has no embedding API)
- Best for: Complex reasoning, long context

### Ollama (Local / Free)
- Requires: Ollama service running (Docker)
- Chat: `ChatOllama` from langchain_ollama (e.g., llama3.1:8b)
- Embedding: `OllamaEmbeddings` from langchain_ollama (e.g., nomic-embed-text)
- Best for: Development, no API cost, offline

## Fallback Chain
```
1. Try configured provider for the task
2. If unavailable → try next in chain: azure_openai → anthropic → ollama
3. If all fail → raise LLMProviderError
```

## LangFuse Integration (Phase 4)
All LLM calls will be traced via LangFuse:
```python
# Every call through the gateway logs:
# - Provider, model name
# - Input/output tokens
# - Latency
# - Cost (calculated)
# - Task type (rag_qa, vision, planning, embedding)
```

## Implementation Reference
See `src/llm/gateway.py` for the current implementation.
See `src/config.py` `LLMSettings` for all configuration options.
