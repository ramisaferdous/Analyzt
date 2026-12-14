# Stage 1: build the React frontend
FROM node:26-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --ignore-scripts
COPY frontend/ ./
RUN npm run build

# Stage 2: the API, which also serves the built frontend from "/"
FROM python:3.13-slim

WORKDIR /app

# git is required for cloning remote repository URLs
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

# Unprivileged runtime user (the base image defaults to root)
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin appuser

# Hash-locked dependencies, prebuilt wheels only (no setup scripts run at install time).
# Regenerate requirements.txt after changing pyproject.toml; see README "Dependency lock files".
COPY requirements.txt ./
RUN pip install --no-cache-dir --only-binary :all: --require-hashes -r requirements.txt

COPY app ./app
COPY --from=web /web/dist ./web

# Writable data folders for repo clones and the Chroma index (named volumes inherit this ownership)
RUN mkdir -p /app/data/repos /app/data/chroma_db \
    && chown -R appuser:appuser /app/data

ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    FRONTEND_DIST_DIR=/app/web

USER appuser

EXPOSE 8000

# Hosts such as Render pass the port to listen on in $PORT; default to 8000 elsewhere.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
