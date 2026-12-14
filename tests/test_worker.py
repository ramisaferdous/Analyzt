import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import app.worker as worker
from app.config import Settings, get_settings
from app.main import create_app
from app.models.schemas import JobStatus
from app.services.job_store import SqlJobStore
from app.services.llm_advisor import OllamaAdvisor
from app.services.pipeline import AnalysisPipeline
from app.services.vector_store import CodeVectorStore

RISKY = (
    "def risky(a, b, c, d, e, f):\n"
    "    if a:\n        return 1\n    if b:\n        return 2\n"
    "    if c:\n        return 3\n    if d:\n        return 4\n"
    "    if e:\n        return 5\n    if f:\n        return 6\n    return 0\n"
)


class FakeEmbedder:
    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[float(len(t)), 1.0] for t in texts]


class DownEmbedder:
    """Simulates Ollama being unreachable."""

    def __init__(self) -> None:
        self.calls = 0

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        raise httpx.ConnectError("ollama unreachable")


def _pipeline(embedder: object) -> AnalysisPipeline:
    def chat(request: httpx.Request) -> httpx.Response:
        content = json.dumps({"explanation": "ok", "refactored_code": "pass"})
        return httpx.Response(200, json={"message": {"content": content}})

    return AnalysisPipeline(
        settings=get_settings(),
        vector_store=CodeVectorStore(embedder=embedder, persist_dir=None),  # type: ignore[arg-type]
        advisor=OllamaAdvisor(client=httpx.Client(transport=httpx.MockTransport(chat))),
    )


class FakeTask:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[dict] = []

    def apply_async(self, **kwargs: object) -> None:
        if self.error:
            raise self.error
        self.calls.append(kwargs)


def _client(settings: Settings) -> tuple[TestClient, object]:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app), app


def test_analyze_enqueues_celery_task_when_redis_configured(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    task = FakeTask()
    monkeypatch.setattr("app.api.routes.run_analysis", task)
    client, app = _client(Settings(redis_url="redis://queue:6379/0"))

    resp = client.post("/api/v1/analyze", json={"local_path": str(tmp_path)})

    assert resp.status_code == 202
    job_id = resp.json()["job_id"]
    assert len(task.calls) == 1
    assert task.calls[0]["args"][0] == job_id
    assert task.calls[0]["args"][1]["local_path"] == str(tmp_path)
    assert task.calls[0]["queue"] == "analysis"
    # Nothing ran in-process: the job waits for a worker.
    assert app.state.job_store.get(job_id).status == JobStatus.PENDING


def test_enqueue_failure_returns_503_and_fails_the_job(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr("app.api.routes.run_analysis", FakeTask(error=OSError("redis down")))
    client, app = _client(Settings(redis_url="redis://queue:6379/0"))

    resp = client.post("/api/v1/analyze", json={"local_path": str(tmp_path)})

    assert resp.status_code == 503
    jobs = app.state.job_store._jobs
    assert [j.status for j in jobs.values()] == [JobStatus.FAILED]


def test_worker_task_completes_job_and_saves_suggestions(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "demo.py").write_text(RISKY, encoding="utf-8")
    store = SqlJobStore("sqlite://")
    monkeypatch.setattr(worker, "_job_store", lambda: store)
    monkeypatch.setattr(worker, "_pipeline", lambda: _pipeline(FakeEmbedder()))
    job = store.create()

    worker.run_analysis.apply(
        args=[job.job_id, {"local_path": str(tmp_path), "min_complexity": 6, "max_issues": 2}]
    ).get()

    done = store.get(job.job_id)
    assert done is not None
    assert done.status == JobStatus.COMPLETED
    assert done.report is not None
    assert len(done.report.suggestions) >= 1
    assert done.progress_done == done.progress_total >= 1


def test_transient_ollama_errors_are_retried_then_recorded_as_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "demo.py").write_text(RISKY, encoding="utf-8")
    store = SqlJobStore("sqlite://")
    embedder = DownEmbedder()
    monkeypatch.setattr(worker, "_job_store", lambda: store)
    monkeypatch.setattr(worker, "_pipeline", lambda: _pipeline(embedder))
    job = store.create()

    worker.run_analysis.apply(args=[job.job_id, {"local_path": str(tmp_path)}]).get()

    failed = store.get(job.job_id)
    assert failed is not None
    assert failed.status == JobStatus.FAILED
    assert "ollama unreachable" in (failed.error or "")
    assert embedder.calls == 3  # first attempt + 2 retries


def test_redis_without_database_is_rejected_at_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://queue:6379/0")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="DATABASE_URL"):
            create_app()
    finally:
        get_settings.cache_clear()
