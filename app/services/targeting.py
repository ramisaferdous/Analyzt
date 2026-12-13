"""Decide which findings deserve an LLM call, and merge findings that share a code chunk."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.models.schemas import CodeChunk, Issue


@dataclass(frozen=True)
class IssueGroup:
    """Findings that one LLM call will address together (same function or class chunk)."""

    primary: Issue
    related: tuple[Issue, ...] = ()


def parse_rule_list(raw: str) -> frozenset[str]:
    """Parse a comma-separated list of rule IDs or names into a lowercase set."""
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())


def is_skipped(issue: Issue, skip_rules: frozenset[str]) -> bool:
    """True if the issue matches a skipped rule by ID (C0304) or pylint name (e.g. in '[name]')."""
    if issue.rule_id.lower() in skip_rules:
        return True
    if issue.message.startswith("[") and "]" in issue.message:
        return issue.message[1:].split("]", 1)[0].lower() in skip_rules
    return False


def _smallest_chunk_containing(issue: Issue, chunks: Iterable[CodeChunk]) -> CodeChunk | None:
    candidates = [
        c
        for c in chunks
        if c.file_path == issue.file_path and c.start_line <= issue.line <= c.end_line
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda c: (c.end_line - c.start_line, c.start_line))


def select_llm_targets(
    issues: Sequence[Issue],
    chunks: Sequence[CodeChunk],
    *,
    skip_rules: frozenset[str],
    max_groups: int,
    max_related: int = 4,
) -> list[IssueGroup]:
    """Return at most max_groups groups, most severe first.

    `issues` must already be sorted by importance (the analyzers sort by severity). Trivial rules
    are dropped; the rest are grouped by the smallest chunk that contains them, so several
    findings in one function cost a single LLM call.
    """
    groups: dict[tuple[object, ...], list[Issue]] = {}
    for issue in issues:
        if is_skipped(issue, skip_rules):
            continue
        chunk = _smallest_chunk_containing(issue, chunks)
        key: tuple[object, ...] = (
            ("chunk", chunk.chunk_id)
            if chunk
            else ("issue", issue.file_path, issue.line, issue.rule_id)
        )
        groups.setdefault(key, []).append(issue)

    selected: list[IssueGroup] = []
    for members in list(groups.values())[:max_groups]:
        selected.append(IssueGroup(primary=members[0], related=tuple(members[1 : 1 + max_related])))
    return selected
