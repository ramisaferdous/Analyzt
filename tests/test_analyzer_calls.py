from pathlib import Path

import pytest

import app.services.static_analyzer as analyzer


def test_each_analyzer_runs_exactly_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "demo.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    calls = {"radon": 0, "pylint": 0}

    def fake_radon(*args: object, **kwargs: object) -> list:
        calls["radon"] += 1
        return []

    def fake_pylint(*args: object, **kwargs: object) -> list:
        calls["pylint"] += 1
        return []

    monkeypatch.setattr(analyzer, "run_radon", fake_radon)
    monkeypatch.setattr(analyzer, "run_pylint", fake_pylint)

    analyzer.analyze_directory(tmp_path)

    assert calls == {"radon": 1, "pylint": 1}
