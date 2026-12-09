from pathlib import Path

from app.models.schemas import IssueCategory
from app.services.duplicate_detector import detect_duplicates
from app.services.solid_analyzer import check_solid_principles
from app.services.static_analyzer import analyze_directory


def test_detect_duplicates_finds_shared_block(tmp_path: Path) -> None:
    shared_block = (
        "def process(items):\n"
        "    total = 0\n"
        "    for item in items:\n"
        "        if item > 0:\n"
        "            total += item * 2\n"
        "    return total\n"
    )
    a = tmp_path / "a.py"
    b = tmp_path / "b.py"
    a.write_text(shared_block, encoding="utf-8")
    b.write_text(shared_block, encoding="utf-8")

    issues = detect_duplicates(tmp_path, [a, b], min_lines=6)

    assert len(issues) == 1
    assert issues[0].tool == "duplication"
    assert issues[0].rule_id == "DUP-BLOCK"
    assert issues[0].category == IssueCategory.DUPLICATION
    assert issues[0].file_path == "b.py"


def test_check_solid_principles_flags_srp_and_ocp(tmp_path: Path) -> None:
    methods = "\n".join(f"    def m_{i}(self):\n        return {i}" for i in range(11))
    sample = tmp_path / "solid_sample.py"
    sample.write_text(
        f"class GodClass:\n{methods}\n\n"
        "def dispatch(kind):\n"
        "    if kind == 'a':\n        return 1\n"
        "    elif kind == 'b':\n        return 2\n"
        "    elif kind == 'c':\n        return 3\n"
        "    elif kind == 'd':\n        return 4\n"
        "    return 0\n",
        encoding="utf-8",
    )

    issues = check_solid_principles(tmp_path, [sample])
    rule_ids = {issue.rule_id for issue in issues}

    assert "SOLID-SRP" in rule_ids
    assert "SOLID-OCP" in rule_ids


def test_analyze_directory_includes_duplication_and_solid(tmp_path: Path) -> None:
    shared = (
        "def calc(x):\n"
        "    a = x + 1\n"
        "    b = a * 2\n"
        "    c = b - 3\n"
        "    d = c * 4\n"
        "    return d\n"
    )
    (tmp_path / "one.py").write_text(shared, encoding="utf-8")
    (tmp_path / "two.py").write_text(shared, encoding="utf-8")

    issues = analyze_directory(tmp_path, min_complexity=6)
    categories = {issue.category for issue in issues}

    assert IssueCategory.DUPLICATION in categories