from collections import Counter

from app.models.schemas import AnalysisReport, IssueSeverity


def _escape_table_cell(text: str) -> str:
    """Escape pipes and newlines so Markdown table rows stay intact."""
    return text.replace("|", "\\|").replace("\n", " ").strip()


def format_report_markdown(report: AnalysisReport) -> str:
    """Render an AnalysisReport as a downloadable Markdown document."""
    severity_counts = Counter(issue.severity for issue in report.issues)
    lines: list[str] = [
        f"# Code-Insight AI Report — `{report.target}`",
        "",
        "## Summary",
        "",
        f"- **Target:** `{report.target}`",
        f"- **Indexed Chunks:** {report.total_chunks}",
        f"- **Total Issues:** {report.total_issues}",
        (
            f"- **Severity Breakdown:** "
            f"{severity_counts[IssueSeverity.HIGH]} high, "
            f"{severity_counts[IssueSeverity.MEDIUM]} medium, "
            f"{severity_counts[IssueSeverity.LOW]} low"
        ),
        "",
    ]

    lines.extend(["## AI Refactoring Suggestions", ""])
    if not report.suggestions:
        lines.extend(["_No AI refactoring suggestions generated._", ""])
    else:
        for idx, suggestion in enumerate(report.suggestions, start=1):
            issue = suggestion.issue
            lines.extend(
                [
                       (
                        f"### {idx}. `{issue.file_path}:{issue.line}` "
                        f"— {issue.tool} (`{issue.rule_id}`)"
                    ),
                    "",
                    (
                        f"- **Severity:** `{issue.severity.value}` | "
                        f"**Category:** `{issue.category.value}`"
                    ),
                    f"- **Finding:** {issue.message}",
                    "",
                    "**Explanation:**",
                    suggestion.explanation,
                    "",
                ]
            )
            if suggestion.unified_diff:
                lines.extend(["```diff", suggestion.unified_diff.rstrip(), "```", ""])
            elif suggestion.suggested_code:
                lines.extend(["```python", suggestion.suggested_code.rstrip(), "```", ""])

    lines.extend(["## All Static-Analysis Findings", ""])
    if not report.issues:
        lines.extend(["_No static-analysis issues found._", ""])
    else:
        lines.extend(
            [
                "| Severity | Tool | Rule | Location | Message |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for issue in report.issues:
            location = f"`{issue.file_path}:{issue.line}`"
            msg = _escape_table_cell(issue.message)
            lines.append(
                f"| {issue.severity.value} | {issue.tool} "
                f"|`{issue.rule_id}` | {location} | {msg} |"
            )
        lines.append("")

    return "\n".join(lines)