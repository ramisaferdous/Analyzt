from pathlib import Path

from app.models.schemas import IssueCategory, IssueSeverity
from app.services.static_analyzer import analyze_directory, discover_python_files


def test_discover_python_files_skips_ignored_dirs(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "good.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "ignored.py").write_text("y = 2\n", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "cached.py").write_text("z = 3\n", encoding="utf-8")

    files = discover_python_files(tmp_path)
    assert [p.name for p in files] == ["good.py"]


def test_analyze_directory_reports_radon_and_pylint_issues(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(
        '''"""Sample module with complexity and lint smells."""


def complex_branching(a, b, c, d, e, f):
    """Function intentionally exceeding cyclomatic complexity threshold."""
    temp_value = 42
    total = 0
    if a > 0:
        total += 1
    elif b > 0:
        total += 2
    if c > 0:
        total += 3
    elif d > 0:
        total += 4
    if e > 0:
        total += 5
    elif f > 0:
        total += 6
    for idx in range(3):
        if idx % 2 == 0:
            total += idx
    return total
''',
        encoding="utf-8",
    )

    issues = analyze_directory(tmp_path, min_complexity=6)

    tools = {issue.tool for issue in issues}
    assert "radon" in tools
    assert "pylint" in tools

    radon_issues = [issue for issue in issues if issue.tool == "radon"]
    assert len(radon_issues) == 1
    assert radon_issues[0].file_path == "sample.py"
    assert radon_issues[0].symbol == "complex_branching"
    assert radon_issues[0].category == IssueCategory.COMPLEXITY
    assert radon_issues[0].score is not None
    assert radon_issues[0].score >= 6

    pylint_issues = [issue for issue in issues if issue.tool == "pylint"]
    assert any("unused-variable" in issue.message for issue in pylint_issues)
    assert all(issue.severity in set(IssueSeverity) for issue in issues)
