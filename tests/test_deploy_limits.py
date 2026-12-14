"""Safeguards for small public deployments: job limits, repo size cap, index cleanup."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.services.pipeline as pipeline_module
from app.config import Settings, get_settings
from app.main import create_app
from app.models.schemas import JobStatus
from app.services.job_store import InMemoryJobStore, JobStore, SqlJobStore
from app.services.llm_advisor import OllamaAdvisor
from app.services.pipeline import AnalysisPipeline
from app.services.vector_store import CodeVectorStore, _sanitize_collection_name


class FakeEmbedder:
    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[float(len(t)), 1.0] for t in texts]


@pytest.fixture(params=["memory", "sql"])
def store(request: pytest.FixtureRequest) -> JobStore:
    return InMemoryJobStore() if request.param == "memory" else SqlJobStore("sqlite://")


def test_create_if_capacity_blocks_until_a_job_finishes(store: JobStore) -> None:
    first = store.create_if_capacity(1)
    assert first is not None
    assert store.create_if_capacity(1) is None

    store.update(first.job_id, status=JobStatus.COMPLETED)

    assert store.create_if_capacity(1) is not None


def test_create_if_capacity_without_limit_always_creates(store: JobStore) -> None:
    created = [store.create_if_capacity(0) for _ in range(3)]
    assert all(job is not None for job in created)


def test_sql_store_ignores_stale_active_jobs() -> None:
    store = SqlJobStore("sqlite://", active_window_seconds=-1)  # every job counts as stale
    assert store.create_if_capacity(1) is not None
    assert store.create_if_capacity(1) is not None


def test_memory_store_drops_oldest_finished_jobs_but_keeps_active_ones() -> None:
    store = InMemoryJobStore(max_stored_jobs=2)
    active = store.create()
    done = store.create()
    store.update(done.job_id, status=JobStatus.COMPLETED)

    newest = store.create()

    assert store.get(done.job_id) is None
    assert store.get(active.job_id) is not None
    assert store.get(newest.job_id) is not None


def test_analyze_returns_429_when_server_is_busy(tmp_path: Path) -> None:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(max_active_jobs=1)
    app.state.job_store.create()  # one job already pending
    client = TestClient(app)

    resp = client.post("/api/v1/analyze", json={"local_path": str(tmp_path)})

    assert resp.status_code == 429
    assert resp.headers["retry-after"] == "60"


def _pipeline(tmp_path: Path, **settings: object) -> tuple[AnalysisPipeline, CodeVectorStore]:
    store = CodeVectorStore(embedder=FakeEmbedder(), persist_dir=tmp_path / "chroma")
    advisor = OllamaAdvisor(base_url="http://127.0.0.1:9", model="unused")
    return AnalysisPipeline(Settings(**settings), store, advisor), store


def _write_sample(root: Path, files: int) -> Path:
    src = root / "src"
    src.mkdir()
    for i in range(files):
        (src / f"m{i}.py").write_text(f"def f{i}(x):\n    return x + {i}\n", encoding="utf-8")
    return src


def test_repository_over_file_limit_is_rejected(tmp_path: Path) -> None:
    pipeline, _ = _pipeline(tmp_path, max_python_files=2)
    src = _write_sample(tmp_path, files=3)

    with pytest.raises(ValueError, match="has 3 Python files; this server analyzes at most 2"):
        pipeline.analyze_path(src, "demo", "demo_job", max_issues=0)


def test_collection_is_dropped_after_analysis(tmp_path: Path) -> None:
    pipeline, store = _pipeline(tmp_path)
    src = _write_sample(tmp_path, files=2)

    report = pipeline.analyze_path(src, "demo", "demo_job", max_issues=0)

    assert report.total_chunks > 0
    names = {c.name for c in store._client.list_collections()}
    assert _sanitize_collection_name("demo_job") not in names


def test_pylint_timeout_setting_is_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    def fake_analyze(target_dir: Path, **kwargs: object) -> list:
        seen.update(kwargs)
        return []

    monkeypatch.setattr(pipeline_module, "analyze_directory", fake_analyze)
    pipeline, _ = _pipeline(tmp_path, pylint_timeout_seconds=300)
    src = _write_sample(tmp_path, files=1)

    pipeline.analyze_path(src, "demo", "demo_job", max_issues=0)

    assert seen["pylint_timeout_seconds"] == 300
