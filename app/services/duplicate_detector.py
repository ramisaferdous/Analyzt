import hashlib
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from app.models.schemas import Issue, IssueCategory, IssueSeverity


@dataclass(frozen=True)
class _LineEntry:
    orig_line: int
    normalized: str


def _normalize_file(file_path: Path) -> list[_LineEntry]:
    """Return non-empty, non-comment lines with their 1-based original line numbers."""
    entries: list[_LineEntry] = []
    raw_lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
    for line_no, raw in enumerate(raw_lines, start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        entries.append(_LineEntry(orig_line=line_no, normalized=stripped))
    return entries


def _relative_posix(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _already_reported(
    seen_spans: set[tuple[str, int]],
    dup_file: str,
    start_line: int,
    min_lines: int,
) -> bool:
    """True if this span, or one starting just before it, was already reported."""
    if (dup_file, start_line) in seen_spans:
        return True
    return any((dup_file, ln) in seen_spans for ln in range(start_line - min_lines, start_line))


def detect_duplicates(
    root: Path,
    py_files: list[Path],
    min_lines: int = 6,
) -> list[Issue]:
    """Find duplicated code blocks of at least min_lines across Python files."""
    if not py_files or min_lines < 2:
        return []

    buckets: dict[str, list[tuple[str, int, int]]] = defaultdict(list)

    for file_path in py_files:
        entries = _normalize_file(file_path)
        if len(entries) < min_lines:
            continue
        rel = _relative_posix(file_path, root)
        for idx in range(len(entries) - min_lines + 1):
            window = entries[idx : idx + min_lines]
            block = "\n".join(item.normalized for item in window)
            digest = hashlib.sha256(block.encode("utf-8")).hexdigest()[:16]
            buckets[digest].append((rel, window[0].orig_line, window[-1].orig_line))

    issues: list[Issue] = []
    seen_spans: set[tuple[str, int]] = set()

    for occurrences in buckets.values():
        if len(occurrences) < 2:
            continue

        primary = occurrences[0]
        for dup_file, start_line, end_line in occurrences[1:]:
            # Avoid spamming overlapping windows from the exact same duplicated block.
            if _already_reported(seen_spans, dup_file, start_line, min_lines):
                continue
            seen_spans.add((dup_file, start_line))

            other_loc = f"{primary[0]}:{primary[1]}-{primary[2]}"
            issues.append(
                Issue(
                    tool="duplication",
                    rule_id="DUP-BLOCK",
                    category=IssueCategory.DUPLICATION,
                    severity=IssueSeverity.MEDIUM,
                    file_path=dup_file,
                    line=start_line,
                    end_line=end_line,
                    message=(
                        f"Duplicated {min_lines}+ line block also appears at {other_loc}."
                    ),
                )
            )

    return issues