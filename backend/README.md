# Backend

Go HTTP server for the university RAG assistant. Serves the web UI, manages chat sessions and admission data in PostgreSQL, and streams answers from the ML microservice over SSE.

## Requirements

- Go 1.24+
- PostgreSQL
- Running ML microservice (`ml/agents_microservice`)

## Configuration

Copy `.env.back_example` to `.env` and fill in connection details:

```env
HTTP_PORT=8082
STATIC_DIR=./static
DATABASE_URL=postgres://postgres:postgres@localhost:5432/rag?sslmode=disable
CHAT_HISTORY_LIMIT=10
SESSION_TTL_DAYS=30
GC_INTERVAL_HOURS=12
ML_API_URL=http://localhost:8000
ML_API_TIMEOUT=60s
INTERNAL_API_TOKEN=change-me
```

Apply SQL migrations from `migrations/` before starting the server.

## Run locally

```bash
go mod download
go run ./cmd/server/main.go
```

## Docker

```bash
docker build -t rag-backend .
docker run -d --name rag-backend -p 8082:8082 --env-file .env rag-backend
```

## Endpoints

- `GET /health` — health check
- `POST /api/v1/ask` — SSE chat stream (`X-Session-ID` header optional)
- `GET /api/v1/history` — paginated session history
- `GET /api/v1/suggestions` — recent user queries
- `GET /api/v1/test/config` — career test questions
- `POST /api/v1/test/submit` — submit career test answers
- `GET /api/v1/roadmap`, `POST /api/v1/roadmap`, `DELETE /api/v1/roadmap/{id}` — admission timeline dates
- `GET /api/v1/scores/yearly`, `GET /api/v1/scores/timeseries` — admission scores
- `POST /internal/unanswered` — store unanswered query (requires `Authorization: Bearer <INTERNAL_API_TOKEN>`)
