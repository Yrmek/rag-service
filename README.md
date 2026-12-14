# University RAG Service

RAG-based assistant for university applicants (BSU Faculty of Radiophysics and Computer Technologies). Answers questions using a curated knowledge base in ChromaDB, live admission score tables in PostgreSQL, and web search fallback with inline source citations.

## Architecture

- **`backend/` (Go)** — HTTP server and SPA web UI:
  - Streams responses from the ML service to the browser over SSE (`POST /api/v1/ask`)
  - Stores chat sessions, message history, inline sources, career test results, admission roadmap dates, and admission score snapshots in PostgreSQL
  - Runs a background session garbage collector (`internal/worker/gc.go`)
  - Exposes an authenticated internal endpoint (`POST /internal/unanswered`) for recording uncovered queries
- **`ml/agents_microservice/` (Python / FastAPI / LangGraph)** — Adaptive RAG graph:
  - Safety filter and query router (`rag`, `web`, `chat`, `direct_answer`, `postgres_score`, `analyze_test`)
  - Query decomposition, session-scoped evidence cache, parallel ChromaDB + web search, LLM sufficiency judge with query rewrite retries, and streaming synthesis
- **`ml/md-chuncker/`, `ml/pdf-chunker/`, `ml/ingest/`** — Document preprocessing and ChromaDB ingestion CLI tools
- **`infra/`** — Docker Compose stack for ChromaDB, Ollama, and HuggingFace Text Embeddings Inference (`intfloat/multilingual-e5-large`)

## Quick Start

1. Start vector store, embeddings, and Ollama (or point `.env` to OpenRouter):

```bash
cd infra
cp .env.infra_example .env
docker compose up -d
```

2. Run PostgreSQL and apply migrations from `backend/migrations/`:

```bash
psql "$DATABASE_URL" -f backend/migrations/001_init_scheme.up.sql
psql "$DATABASE_URL" -f backend/migrations/002_event_source.up.sql
```

3. Index documents from `ml/info_db/` using `ml/md-chuncker` and `ml/ingest`.

4. Start the ML microservice:

```bash
cd ml/agents_microservice
cp .env.ml_service.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

5. Start the Go backend:

```bash
cd backend
cp .env.back_example .env
go run ./cmd/server/main.go
```

The web UI will be available at `http://localhost:8082`.
