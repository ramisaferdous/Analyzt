# Analyzt AI

AI-powered Python code-review assistant combining deterministic static analysis (`radon`, `pylint`, AST-based SOLID heuristics, and duplicate-block detection) with local RAG refactoring suggestions via **ChromaDB** and **Ollama**.

## Features

- **Static Analysis Engine:** Cyclomatic complexity (`radon`), lint/smells (`pylint`), duplicate-block detection, and AST-based SOLID checks (SRP, OCP, ISP).
- **AST Code Chunker & RAG:** Splits Python files by function/class, indexes embeddings in ChromaDB (`nomic-embed-text`), and retrieves same-file + cross-file context for each issue.
- **Local LLM Refactoring + Diffs:** Generates explanations and unified diffs via local Ollama without sending code to external APIs.
- **React + TypeScript UI:** Submit local paths or Git URLs, monitor live job progress, filter findings, view color-coded diffs, and download Markdown reports.

## Local Development

### 1. Start Ollama & pull models
```powershell
docker run -d --name ollama -p 11434:11434 -v ollama_data:/root/.ollama ollama/ollama
docker exec -it ollama ollama pull nomic-embed-text
docker exec -it ollama ollama pull llama3.2:1b
```

### 2. Backend (FastAPI)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
.\.venv\Scripts\uvicorn.exe app.main:app --reload --reload-dir app
```

### 3. Frontend (Vite + React + TS)
```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` (or Swagger UI at `http://127.0.0.1:8000/docs`).

## Docker Compose

```powershell
docker compose up --build
```
Pull models into the Compose Ollama container once running:
```powershell
docker compose exec ollama ollama pull nomic-embed-text
docker compose exec ollama ollama pull llama3.2:1b
```

## Choosing an LLM provider

Suggestions come from a pluggable LLM layer (`LLM_PROVIDER`):

| Provider | Setting | Notes |
|---|---|---|
| Local Ollama (default) | `LLM_PROVIDER=ollama` | Free and private; slow without a GPU. |
| Any OpenAI-compatible API | `LLM_PROVIDER=openai_compatible` + `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | OpenAI, Gemini's compatible endpoint, Groq, OpenRouter, vLLM... Rate limits (HTTP 429) are retried automatically. |

> **Privacy:** with a hosted provider, the code snippets being reviewed are sent to that provider. Free tiers may use submitted content to improve their products, so do not analyze private code with them. The API key is read from the environment only; it is never logged or exposed by `/health`.

Embeddings for the vector index still use Ollama's small `nomic-embed-text` model in both modes.

## Scaling: Celery + Redis + PostgreSQL

By default jobs run inside the API process with an in-memory job store, which is perfect for local development. For a production-style deployment, set `DATABASE_URL` and `REDIS_URL` (see `.env.example`); `docker compose up --build` does this for you:

```
 Browser -> nginx -> FastAPI --(enqueue)--> Redis --> Celery worker(s) --> Ollama
                        |                                   |
                        +------------- PostgreSQL <---------+   (job state + partial results)
```

- **Durable jobs:** state lives in PostgreSQL, so API restarts and multiple API instances are safe.
- **Live results:** each suggestion is saved the moment the LLM finishes it; the UI shows them while the job is still running.
- **Horizontal scaling:** `docker compose up --scale worker=3`. Workers take one job at a time and retry transient Ollama connection errors with exponential backoff.
- **Fail-safe API:** if the queue is down, `POST /api/v1/analyze` returns `503` instead of silently losing the job.

## API Endpoints

- `GET /health` — Service & Ollama config health check
- `POST /api/v1/analyze` — Queue an analysis (`repo_url` or `local_path`)
- `GET /api/v1/jobs/{job_id}` — Poll job status and full JSON report
- `GET /api/v1/jobs/{job_id}/report.md` — Download report as Markdown

## Tests & Linting

```powershell
.\.venv\Scripts\python.exe -m ruff check app tests
.\.venv\Scripts\python.exe -m pytest -v
```