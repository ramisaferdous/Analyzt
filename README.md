# Analyzt AI

[![CI](https://github.com/ramisaferdous/Analyzt/actions/workflows/ci.yml/badge.svg)](https://github.com/ramisaferdous/Analyzt/actions/workflows/ci.yml)

**Live demo:** <https://analyzt.onrender.com> (free instance: the first visit after a quiet period takes about a minute to wake up). Deployment guide: [DEPLOY.md](DEPLOY.md).

AI-powered Python code-review assistant combining deterministic static analysis (`radon`, `pylint`, AST-based SOLID heuristics, and duplicate-block detection) with RAG refactoring suggestions via **ChromaDB** and a pluggable LLM: local **Ollama** or a hosted OpenAI-compatible API such as **Gemini**.

## Features

- **Static Analysis Engine:** Cyclomatic complexity (`radon`), lint/smells (`pylint`), duplicate-block detection, and AST-based SOLID checks (SRP, OCP, ISP).
- **AST Code Chunker & RAG:** Splits Python files by function/class, indexes embeddings in ChromaDB (`nomic-embed-text`), and retrieves same-file + cross-file context for each issue.
- **LLM Refactoring + Diffs:** Generates explanations and unified diffs with local Ollama (code never leaves your machine) or any OpenAI-compatible API such as Gemini.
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

Docker Compose needs a database password: copy `.env.example` to `.env` and set `POSTGRES_PASSWORD` (the stack refuses to start without it, so no default password lives in the repo).

```powershell
docker compose up --build
```
Pull models into the Compose Ollama container once running:
```powershell
docker compose exec ollama ollama pull nomic-embed-text
docker compose exec ollama ollama pull llama3.2:1b
```

## Deploying

The root `Dockerfile` builds a single image that serves both the API and the built frontend,
listening on `$PORT` (default 8000). [`render.yaml`](render.yaml) deploys it to Render's free plan
with Gemini as the LLM; [DEPLOY.md](DEPLOY.md) has the step-by-step guide and the free-plan limits.

## Choosing an LLM provider

Suggestions come from a pluggable LLM layer (`LLM_PROVIDER`):

| Provider | Setting | Notes |
|---|---|---|
| Local Ollama (default) | `LLM_PROVIDER=ollama` | Free and private; slow without a GPU. |
| Any OpenAI-compatible API | `LLM_PROVIDER=openai_compatible` + `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | OpenAI, Gemini's compatible endpoint, Groq, OpenRouter, vLLM... Rate limits (HTTP 429) are retried automatically. |

> **Privacy:** with a hosted provider, the code snippets being reviewed are sent to that provider. Free tiers may use submitted content to improve their products, so do not analyze private code with them. The API key is read from the environment only; it is never logged or exposed by `/health`.

Embeddings for the vector index are pluggable the same way (`EMBED_PROVIDER`):

| Provider | Setting | Notes |
|---|---|---|
| Local Ollama (default) | `EMBED_PROVIDER=ollama` | Uses `OLLAMA_EMBED_MODEL` (`nomic-embed-text`). |
| Any OpenAI-compatible API | `EMBED_PROVIDER=openai_compatible` + `EMBED_MODEL` | `EMBED_BASE_URL` / `EMBED_API_KEY` default to the `LLM_*` values. |

With both set to `openai_compatible`, the app needs no Ollama at all. For example, with one
Gemini API key:

```env
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_MODEL=<a current Gemini Flash model>
LLM_API_KEY=<your key>
EMBED_PROVIDER=openai_compatible
EMBED_MODEL=gemini-embedding-001
```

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

### Continuous integration

Every push and pull request runs these checks in GitHub Actions (`.github/workflows/ci.yml`):

| Job | What it verifies |
|---|---|
| Backend | `ruff` + unit tests on Python 3.10, 3.12 and 3.13 |
| Integration | A real Redis, PostgreSQL and Celery worker process run a full analysis end to end, results stream in while the job runs, and the finished job survives an API restart |
| Frontend | `npm ci`, ESLint and the production build |
| Docker | Both images build, and the API container answers `/health` |
| Security | `pip-audit` and `npm audit` (informational) |

Dependabot opens weekly update PRs for pip, npm, Docker and the Actions themselves.

To run the integration test locally you need Redis and PostgreSQL, for example:

```powershell
docker run -d --name it-redis -p 6379:6379 redis:7-alpine
docker run -d --name it-pg -p 5432:5432 -e POSTGRES_USER=analyzt -e POSTGRES_PASSWORD=analyzt -e POSTGRES_DB=analyzt postgres:16-alpine
$env:RUN_INTEGRATION = "1"
$env:INTEGRATION_REDIS_URL = "redis://localhost:6379/0"
$env:INTEGRATION_DATABASE_URL = "postgresql+psycopg://analyzt:analyzt@localhost:5432/analyzt"
.\.venv\Scripts\python.exe -m pytest tests/test_integration_stack.py -v
```

> The integration test starts a Celery worker, which uses `fork`; on Windows run it inside WSL2 or Docker (it is skipped unless `RUN_INTEGRATION=1`).

### Dependency lock files

CI and the Docker image install Python packages from hash-pinned lock files, using prebuilt
wheels only (`--only-binary :all: --require-hashes`), so every build gets the exact same,
verified packages and no package setup scripts run at install time:

| File | Contents | Used by |
|---|---|---|
| `requirements.txt` | runtime dependencies | `Dockerfile` |
| `requirements-dev.txt` | runtime + dev tools (pytest, ruff, pip-audit) | CI |

`pyproject.toml` stays the source of truth. After changing its dependencies, regenerate both
files with [uv](https://docs.astral.sh/uv/) and commit them together:

```powershell
uv pip compile pyproject.toml --universal --python-version 3.10 --generate-hashes --only-binary :all: -o requirements.txt
uv pip compile pyproject.toml --extra dev --universal --python-version 3.10 --generate-hashes --only-binary :all: -o requirements-dev.txt
```

For local development `pip install -e ".[dev]"` still works as before.
