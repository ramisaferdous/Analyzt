import json
from pathlib import Path

import httpx

from app.config import Settings, get_settings
from app.models.schemas import CodeChunk, Issue, IssueCategory, IssueSeverity
from app.services.llm_advisor import OllamaAdvisor
from app.services.pipeline import AnalysisPipeline
from app.services.targeting import is_skipped, parse_rule_list, select_llm_targets
from app.services.vector_store import CodeVectorStore

SKIP = parse_rule_list("C0301, C0303 ,missing-final-newline")


def _issue(
    line: int,
    rule: str = "CC-C",
    severity: IssueSeverity = IssueSeverity.HIGH,
    file: str = "a.py",
    message: str = "m",
) -> Issue:
    return Issue(
        tool="pylint",
        rule_id=rule,
        category=IssueCategory.SMELL,
        severity=severity,
        file_path=file,
        line=line,
        message=message,
    )


def _chunk(start: int, end: int, file: str = "a.py") -> CodeChunk:
    return CodeChunk(
        chunk_id=f"{file}:{start}-{end}",
        file_path=file,
        start_line=start,
        end_line=end,
        kind="function",
        content="x",
    )


def test_parse_rule_list_normalizes() -> None:
    assert SKIP == {"c0301", "c0303", "missing-final-newline"}
    assert parse_rule_list("") == frozenset()


def test_is_skipped_matches_id_or_pylint_name() -> None:
    assert is_skipped(_issue(1, rule="C0303"), SKIP)
    named = _issue(1, rule="C0304", message="[missing-final-newline] Final newline")
    assert is_skipped(named, SKIP)
    assert not is_skipped(_issue(1, rule="W0611", message="[unused-import] x"), SKIP)


def test_findings_in_one_chunk_share_a_single_group() -> None:
    issues = [_issue(5, "R1"), _issue(8, "R2", IssueSeverity.MEDIUM), _issue(40, "R3")]
    chunks = [_chunk(1, 20), _chunk(30, 50)]

    groups = select_llm_targets(issues, chunks, skip_rules=SKIP, max_groups=10)

    assert [(g.primary.rule_id, [r.rule_id for r in g.related]) for g in groups] == [
        ("R1", ["R2"]),
        ("R3", []),
    ]


def test_trivial_rules_are_dropped() -> None:
    issues = [_issue(3, "C0303"), _issue(4, "C0301"), _issue(5, "R1")]

    groups = select_llm_targets(issues, [_chunk(1, 20)], skip_rules=SKIP, max_groups=10)

    assert len(groups) == 1
    assert groups[0].primary.rule_id == "R1"
    assert groups[0].related == ()  # the trivial ones were not smuggled in as related


def test_budget_counts_groups_and_keeps_most_severe_first() -> None:
    issues = [_issue(5, "A"), _issue(6, "B"), _issue(25, "C"), _issue(45, "D")]
    chunks = [_chunk(1, 10), _chunk(20, 30), _chunk(40, 50)]

    groups = select_llm_targets(issues, chunks, skip_rules=SKIP, max_groups=2)

    assert [g.primary.rule_id for g in groups] == ["A", "C"]
    assert [r.rule_id for r in groups[0].related] == ["B"]  # 2 calls still cover 3 findings


def test_related_findings_are_capped() -> None:
    issues = [_issue(i, f"R{i}") for i in range(1, 9)]

    groups = select_llm_targets(
        issues, [_chunk(1, 20)], skip_rules=SKIP, max_groups=5, max_related=3
    )

    assert len(groups) == 1
    assert len(groups[0].related) == 3


def test_smallest_enclosing_chunk_wins_and_unchunked_issues_stand_alone() -> None:
    issues = [_issue(12, "A"), _issue(90, "B"), _issue(91, "C")]
    chunks = [_chunk(1, 100), _chunk(10, 15)]

    groups = select_llm_targets(issues, chunks, skip_rules=SKIP, max_groups=10)

    assert [g.primary.rule_id for g in groups] == ["A", "B"]
    assert [r.rule_id for r in groups[1].related] == ["C"]  # both fall in the big chunk only


def test_issues_without_a_chunk_are_not_merged() -> None:
    issues = [_issue(5, "A", file="x.py"), _issue(6, "B", file="x.py")]

    groups = select_llm_targets(issues, [], skip_rules=SKIP, max_groups=10)

    assert [g.primary.rule_id for g in groups] == ["A", "B"]


def test_prompt_lists_related_findings_only_when_present() -> None:
    advisor = OllamaAdvisor()
    main, other = _issue(5, "R1", message="too many args"), _issue(6, "R2", message="too deep")

    alone = advisor._build_user_prompt(main, [_chunk(1, 10)])
    together = advisor._build_user_prompt(main, [_chunk(1, 10)], [other])

    assert "Related findings" not in alone
    assert "R2" in together
    assert "too deep" in together


class FakeEmbedder:
    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[float(len(t)), 1.0] for t in texts]


def test_pipeline_makes_one_call_per_function_and_reports_related_findings(tmp_path: Path) -> None:
    (tmp_path / "demo.py").write_text(
        "def risky(a, b, c, d, e, f, g):\n"
        + "".join(f"    if {v}:\n        return {i}\n" for i, v in enumerate("abcdefg"))
        + "    return 0\n",
        encoding="utf-8",
    )
    prompts: list[str] = []

    def chat(request: httpx.Request) -> httpx.Response:
        prompts.append(json.loads(request.content)["messages"][1]["content"])
        content = json.dumps({"explanation": "Split it.", "refactored_code": "pass"})
        return httpx.Response(200, json={"message": {"content": content}})

    pipeline = AnalysisPipeline(
        settings=Settings(),
        vector_store=CodeVectorStore(embedder=FakeEmbedder(), persist_dir=None),
        advisor=OllamaAdvisor(client=httpx.Client(transport=httpx.MockTransport(chat))),
    )

    report = pipeline.analyze_path(tmp_path, "demo", "demo_targeting", max_issues=10)

    assert report.total_issues >= 2, "expected several findings in one function"
    assert len(report.suggestions) == len(prompts) == 1  # one call covers them all
    suggestion = report.suggestions[0]
    cap = Settings().llm_max_related_issues
    assert len(suggestion.related_issues) == min(report.total_issues - 1, cap)
    assert "Related findings" in prompts[0]


def test_settings_expose_skip_rule_set() -> None:
    assert "c0304" in get_settings().llm_skip_rule_set
