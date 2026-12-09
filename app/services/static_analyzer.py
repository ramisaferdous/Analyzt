import json
import logging
import os
import subprocess
import sys
from pathlib import Path

from radon.complexity import cc_rank, cc_visit

from app.models.schemas import Issue, IssueCategory, IssueSeverity

from app.services.duplicate_detector import detect_duplicates
from app.services.solid_analyzer import check_solid_principles

logger = logging.getLogger(__name__)

IGNORED_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "node_modules",
        "dist",
        "build",
    }
)

_PYLINT_TYPE_TO_SEVERITY: dict[str, IssueSeverity] = {
    "fatal": IssueSeverity.HIGH,
    "error": IssueSeverity.HIGH,
    "warning": IssueSeverity.MEDIUM,
    "refactor": IssueSeverity.MEDIUM,
    "convention": IssueSeverity.LOW,
    "info": IssueSeverity.LOW,
}

_PYLINT_TYPE_TO_CATEGORY: dict[str, IssueCategory] = {
    "fatal": IssueCategory.ERROR,
    "error": IssueCategory.ERROR,
    "warning": IssueCategory.SMELL,
    "refactor": IssueCategory.SMELL,
    "convention": IssueCategory.STYLE,
    "info": IssueCategory.STYLE,
}

_SEVERITY_RANK: dict[IssueSeverity, int] = {
    IssueSeverity.HIGH: 0,
    IssueSeverity.MEDIUM: 1,
    IssueSeverity.LOW: 2,
}


def discover_python_files(target_dir: Path) -> list[Path]:
    """Return sorted Python files under target_dir, skipping common build/venv folders."""
    root = target_dir.resolve()
    if not root.is_dir():
        raise ValueError(f"Target path is not a directory: {target_dir}")

    discovered: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
        for filename in sorted(filenames):
            if filename.endswith(".py"):
                discovered.append(Path(dirpath) / filename)
    return discovered


def _to_relative_posix(path: Path, root: Path) -> str:
    resolved = path if path.is_absolute() else (root / path)
    try:
        return resolved.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _complexity_severity(complexity: int) -> IssueSeverity:
    if complexity >= 15:
        return IssueSeverity.HIGH
    if complexity >= 10:
        return IssueSeverity.MEDIUM
    return IssueSeverity.LOW


def run_radon(root: Path, py_files: list[Path], min_complexity: int = 6) -> list[Issue]:
    """Run radon cyclomatic complexity checks over Python files."""
    issues: list[Issue] = []
    for file_path in py_files:
        try:
            source = file_path.read_text(encoding="utf-8", errors="replace")
            blocks = cc_visit(source)
        except SyntaxError as exc:
            logger.warning("Skipping radon on %s due to SyntaxError: %s", file_path, exc)
            continue

        rel_path = _to_relative_posix(file_path, root)
        for block in blocks:
            if block.complexity < min_complexity:
                continue
            rank = cc_rank(block.complexity)
            issues.append(
                Issue(
                    tool="radon",
                    rule_id=f"CC-{rank}",
                    category=IssueCategory.COMPLEXITY,
                    severity=_complexity_severity(block.complexity),
                    file_path=rel_path,
                    line=max(1, block.lineno),
                    end_line=getattr(block, "endline", None),
                    symbol=block.name,
                    message=(
                        f"Cyclomatic complexity of '{block.name}' is {block.complexity} "
                        f"(rank {rank}, threshold {min_complexity})."
                    ),
                    score=float(block.complexity),
                )
            )
    return issues


def run_pylint(
    root: Path,
    py_files: list[Path],
    timeout_seconds: int = 60,
) -> list[Issue]:
    """Run pylint in JSON mode on the given Python files."""
    if not py_files:
        return []

    cmd = [
        sys.executable,
        "-m",
        "pylint",
        "--output-format=json",
        "--reports=no",
        "--score=no",
        *[str(p) for p in py_files],
    ]
    try:
        completed = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        logger.warning("pylint timed out after %ss on %s", timeout_seconds, root)
        return []

    raw = completed.stdout.strip()
    if not raw:
        if completed.returncode & 32:
            logger.warning("pylint failed with usage error: %s", completed.stderr.strip())
        return []

    try:
        entries = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.warning("Failed to parse pylint JSON output: %s", exc)
        return []

    issues: list[Issue] = []
    for entry in entries:
        msg_type = str(entry.get("type", "warning")).lower()
        symbol = entry.get("symbol") or entry.get("message-id") or "pylint-issue"
        obj_name = entry.get("obj") or None
        raw_path = Path(entry.get("path", ""))

        issues.append(
            Issue(
                tool="pylint",
                rule_id=str(entry.get("message-id") or symbol),
                category=_PYLINT_TYPE_TO_CATEGORY.get(msg_type, IssueCategory.SMELL),
                severity=_PYLINT_TYPE_TO_SEVERITY.get(msg_type, IssueSeverity.LOW),
                file_path=_to_relative_posix(raw_path, root),
                line=max(1, int(entry.get("line") or 1)),
                end_line=entry.get("endLine"),
                symbol=obj_name,
                message=f"[{symbol}] {entry.get('message', '').strip()}",
            )
        )
    return issues


def analyze_directory(
    target_dir: Path,
    min_complexity: int = 6,
    pylint_timeout_seconds: int = 60,
) -> list[Issue]:
    """Run all configured static analyzers on target_dir and return sorted Issues."""
    root = target_dir.resolve()
    py_files = discover_python_files(root)
    if not py_files:
        return []

    issues = run_radon(root, py_files, min_complexity=min_complexity)
    issues.extend(run_pylint(root, py_files, timeout_seconds=pylint_timeout_seconds))
    issues = run_radon(root, py_files, min_complexity=min_complexity)
    issues.extend(run_pylint(root, py_files, timeout_seconds=pylint_timeout_seconds))
    issues.extend(detect_duplicates(root, py_files))
    issues.extend(check_solid_principles(root, py_files))
    issues.sort(key=lambda item: (_SEVERITY_RANK[item.severity], item.file_path, item.line))
    return issues
    issues.sort(key=lambda item: (_SEVERITY_RANK[item.severity], item.file_path, item.line))
    return issues
