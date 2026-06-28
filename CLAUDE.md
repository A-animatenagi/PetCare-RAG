# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

PetCare-RAG is a Retrieval-Augmented Generation (RAG) intelligent pet care Q&A system. It indexes pet care/medical documents, then answers user questions by retrieving relevant chunks and feeding them as context to an LLM. Built with FastAPI + LangChain + Chroma.

## Commands

```bash
# Install dependencies (inside .venv)
.venv/Scripts/python -m pip install -r requirements.txt

# Run the dev server
.venv/Scripts/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Run all tests
.venv/Scripts/python -m pytest tests/ -v

# Run a single test file
.venv/Scripts/python -m pytest tests/test_chat.py -v

# Run a single test
.venv/Scripts/python -m pytest tests/test_chat.py::test_chat_empty_question -v
```

## Architecture

```
app/
├── main.py              # FastAPI app + Jinja2 + static files, lifespan manages DB init
├── config.py            # pydantic-settings from .env, cached via lru_cache
├── api/
│   ├── deps.py          # DI: get_db → AsyncSession
│   └── v1/
│       ├── router.py    # Aggregates all v1 sub-routers under /api/v1
│       ├── chat.py      # POST /chat (sync), POST /chat/stream (SSE)
│       ├── knowledge_base.py  # CRUD /knowledge-bases
│       ├── document.py  # Upload/list/delete documents, background ingestion
│       ├── conversation.py    # CRUD /conversations
│       └── system.py    # GET /health, GET/PUT /config
├── core/
│   ├── rag_engine.py    # RAGEngine: orchestrates retrieve → prompt → generate
│   ├── retriever.py     # HybridRetriever: vector search + BM25 + RRF fusion
│   ├── llm.py           # ChatOpenAI wrapper (DeepSeek/OpenAI-compatible), sync + stream
│   ├── embedding.py     # Embedding dispatch: HuggingFace local or OpenAI-compatible API
│   ├── splitter.py      # RecursiveCharacterTextSplitter with Chinese-aware separators
│   └── prompt.py        # RAG system prompt templates, history formatting
├── models/
│   ├── base.py          # SQLAlchemy DeclarativeBase
│   ├── knowledge_base.py  # KnowledgeBase ORM (id, name, description)
│   ├── document.py      # Document ORM (status: pending→processing→completed/failed)
│   ├── conversation.py  # Conversation + Message ORMs (role: user/assistant)
│   └── schemas.py       # Pydantic request/response models (API contracts)
├── db/
│   ├── session.py       # Async SQLAlchemy engine (SQLite+aiosqlite, WAL mode)
│   ├── vector_store.py  # Chroma PersistentClient — one collection per KB (kb_{id})
│   └── redis_client.py  # Redis client with graceful degradation (reserved)
├── services/
│   ├── chat.py          # Conversation creation + message persistence helpers
│   └── ingestion.py     # Document pipeline: load → split → embed → Chroma add
├── templates/           # Jinja2 HTML pages ({[ ]} delimiters for Alpine.js compat)
└── static/              # CSS, etc.
```

## Key Design Decisions

- **Hybrid retrieval**: Vector semantic search + BM25 keyword search fused via RRF (Reciprocal Rank Fusion). Weights configurable via `VECTOR_WEIGHT`/`BM25_WEIGHT`.
- **Document ingestion is async**: Upload endpoint creates a `PENDING` record, commits immediately, then offloads processing to a `BackgroundTasks` task. Frontend polls `/documents/{id}/status`.
- **SSE streaming**: `/chat/stream` commits the user message before entering the SSE generator; the assistant message is saved at stream end via a fresh DB session (`_db_generator`). This avoids holding write locks during LLM generation.
- **Per-KB Chroma collections**: Each knowledge base maps to `kb_{id}` collection. Deleting a KB cascades: SQLAlchemy `delete-orphan` on ORM + `delete_collection()` on Chroma.
- **SQLite WAL mode**: Enabled at startup for better read/write concurrency.
- **Test isolation**: `conftest.py` sets `DATABASE_URL` and `CHROMA_PERSIST_DIR` env vars before import, directing tests to `data/test_*` paths. Each test KB is created with a random name and cleaned up.
- **Config is runtime-mutable**: `PUT /api/v1/config` updates retrieval params on the cached `Settings` instance (does not persist to `.env`).

## Configuration

Copy `.env.example` to `.env` and fill in API keys. Key env vars:

- `LLM_PROVIDER` / `LLM_MODEL` / `LLM_API_KEY` / `LLM_BASE_URL` — LLM (defaults to DeepSeek)
- `EMBEDDING_PROVIDER` — `huggingface` (local, default `BAAI/bge-small-zh-v1.5`) or `openai` (API)
- `DATABASE_URL` — SQLite path (default `./data/petcare.db`)
- `CHROMA_PERSIST_DIR` — Chroma data directory (default `./data/chroma`)
- `RETRIEVAL_TOP_K`, `RETRIEVAL_SIMILARITY_THRESHOLD`, `BM25_WEIGHT`, `VECTOR_WEIGHT`
- `CHUNK_SIZE`, `CHUNK_OVERLAP`
