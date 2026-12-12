import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.api.routes import get_pipeline
from app.config import Settings, get_settings
from app.main import create_app
from app.services.job_store import SqlJobStore
from app.services.llm_advisor import OllamaAdvisor
from app.services.pipeline import AnalysisPipeline
from app.services.vector_store import CodeVectorStore


class FakeEmbedder:
    """Minimal deterministic embedder for API integration tests."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[float(len(t)), 1.0] for t in texts]


def test_health_and_validation_errors() -> None:
    client = TestClient(create_app())

    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/jobs/does-not-exist").status_code == 404

    bad_empty = client.post("/api/v1/analyze", json={})
    assert bad_empty.status_code == 422

    bad_both = client.post(
        "/api/v1/analyze",
        json={"repo_url": "https://github.com/org/repo", "local_path": "."},
    )
    assert bad_both.status_code == 422


def test_analyze_local_directory_end_to_end(tmp_path: Path) -> None:
    sample = tmp_path / "demo.py"
    sample.write_text(
        "def risky(a, b, c, d, e, f):\n"
        "    unused_val = 10\n"
        "    if a:\n"
        "        return 1\n"
        "    if b:\n"
        "        return 2\n"
        "    if c:\n"
        "        return 3\n"
        "    if d:\n"
        "        return 4\n"
        "    if e:\n"
        "        return 5\n"
        "    if f:\n"
        "        return 6\n"
        "    return unused_val\n",
        encoding="utf-8",
    )

    def chat_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "explanation": "Simplify repeated conditions with a loop.",
"refactored_code": (
    "def risky(*flags):\n"
    "    return next((i + 1 for i, f in enumerate(flags) if f), 10)"
),                        }
                    )
                }
            },
        )

    app = create_app()
    fake_client = httpx.Client(transport=httpx.MockTransport(chat_handler))
    test_pipeline = AnalysisPipeline(
        settings=get_settings(),
        vector_store=CodeVectorStore(embedder=FakeEmbedder(), persist_dir=None),
        advisor=OllamaAdvisor(client=fake_client),
    )
    app.dependency_overrides[get_pipeline] = lambda: test_pipeline

    client = TestClient(app)
    create_resp = client.post(
        "/api/v1/analyze",
        json={"local_path": str(tmp_path), "min_complexity": 6, "max_issues": 2},
    )
    assert create_resp.status_code == 202
    job_id = create_resp.json()["job_id"]

    status_resp = client.get(f"/api/v1/jobs/{job_id}")
    assert status_resp.status_code == 200
    body = status_resp.json()
    assert body["status"] == "completed"
    assert body["report"]["total_issues"] >= 1
    assert len(body["report"]["suggestions"]) >= 1
    assert body["report"]["suggestions"][0]["unified_diff"] != ""

    
    md_resp = client.get(f"/api/v1/jobs/{job_id}/report.md")
    assert md_resp.status_code == 200
    assert "text/markdown" in md_resp.headers["content-type"]
    assert "# Analyzt AI Report" in md_resp.text
    assert "```diff" in md_resp.text
    
def test_export_markdown_returns_404_and_409_for_incomplete_jobs() -> None:
    app = create_app()
    pending_job = app.state.job_store.create()
    client = TestClient(app)

    assert client.get("/api/v1/jobs/missing/report.md").status_code == 404
    assert client.get(f"/api/v1/jobs/{pending_job.job_id}/report.md").status_code == 409



def test_local_path_rejected_when_disabled(tmp_path: Path) -> None:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(allow_local_path=False)
    client = TestClient(app)

    resp = client.post("/api/v1/analyze", json={"local_path": str(tmp_path)})

    assert resp.status_code == 403


def test_api_works_with_sql_job_store() -> None:
    app = create_app()
    app.state.job_store = SqlJobStore("sqlite://")
    client = TestClient(app)

    pending = app.state.job_store.create()
    body = client.get(f"/api/v1/jobs/{pending.job_id}").json()

    assert body["status"] == "pending"
    assert body["progress_done"] == 0
    assert client.get(f"/api/v1/jobs/{pending.job_id}/report.md").status_code == 409
