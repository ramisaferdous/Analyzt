"""The UI reads server limits from /api/v1/config; the server enforces its own caps."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app
from app.services.llm_advisor import OllamaAdvisor
from app.services.pipeline import AnalysisPipeline
from app.services.vector_store import CodeVectorStore


class FakeEmbedder:
    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[float(len(t)), 1.0] for t in texts]


class CountingAdvisor(OllamaAdvisor):
    def __init__(self) -> None:
        super().__init__(base_url="http://127.0.0.1:9", model="unused")
        self.calls = 0

    def _complete(self, system_prompt: str, user_prompt: str) -> str:
        self.calls += 1
        return '{"explanation": "ok", "refactored_code": "pass"}'


def test_config_reflects_public_settings() -> None:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(
        allow_local_path=False,
        max_issues_for_llm=5,
        max_python_files=150,
        demo_repo_url="https://github.com/pallets/itsdangerous",
        llm_api_key="secret-value",
    )

    resp = TestClient(app).get("/api/v1/config")

    assert resp.json() == {
        "allow_local_path": False,
        "max_issues": 5,
        "max_python_files": 150,
        "demo_repo_url": "https://github.com/pallets/itsdangerous",
    }
    assert "secret-value" not in resp.text


def test_config_defaults_for_local_development() -> None:
    body = TestClient(create_app()).get("/api/v1/config").json()

    assert body["allow_local_path"] is True
    assert body["demo_repo_url"] is None


def test_request_cannot_exceed_server_suggestion_cap(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    for i in range(4):
        branches = "\n".join(f"    if x == {j}:\n        return {j}" for j in range(12))
        (src / f"m{i}.py").write_text(f"def f{i}(x):\n{branches}\n    return -1\n", "utf-8")
    advisor = CountingAdvisor()
    store = CodeVectorStore(embedder=FakeEmbedder(), persist_dir=None)
    pipeline = AnalysisPipeline(Settings(max_issues_for_llm=2), store, advisor)

    report = pipeline.analyze_path(src, "demo", "cap_job", max_issues=20)

    assert report.total_issues >= 4
    assert advisor.calls == 2
