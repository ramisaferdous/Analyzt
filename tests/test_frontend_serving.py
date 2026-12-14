"""The API can also serve the built React app, so one service hosts the whole site."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.config import Settings


def _app_with_frontend(monkeypatch: pytest.MonkeyPatch, dist: Path | None):
    settings = Settings(frontend_dist_dir=str(dist) if dist else None)
    monkeypatch.setattr(main_module, "get_settings", lambda: settings)
    return main_module.create_app()


def _dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<div id="root"></div>', encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    return dist


def test_serves_index_and_assets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(_app_with_frontend(monkeypatch, _dist(tmp_path)))

    index = client.get("/")
    asset = client.get("/assets/app.js")

    assert index.status_code == 200
    assert '<div id="root">' in index.text
    assert asset.status_code == 200


def test_api_routes_take_priority_over_static_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = TestClient(_app_with_frontend(monkeypatch, _dist(tmp_path)))

    health = client.get("/health")
    missing_job = client.get("/api/v1/jobs/nope")
    docs = client.get("/docs")

    assert health.json()["status"] == "ok"
    assert missing_job.status_code == 404
    assert missing_job.json() == {"detail": "Job not found."}
    assert docs.status_code == 200


def test_no_frontend_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(_app_with_frontend(monkeypatch, None))
    assert client.get("/").status_code == 404


def test_missing_build_fails_fast(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RuntimeError, match="no index.html"):
        _app_with_frontend(monkeypatch, tmp_path / "empty")
