from pathlib import Path

import httpx
import pytest

from app.config import get_settings
from app.models.schemas import (
    AnalysisReport,
    AnalyzeRequest,
    Issue,
    IssueCategory,
    IssueSeverity,
    JobStatus,
    RefactorSuggestion,
)
from app.services.job_store import InMemoryJobStore, JobStore, SqlJobStore, create_job_store
from app.services.llm_advisor import OllamaAdvisor
from app.services.pipeline import AnalysisPipeline, execute_analysis_job
from app.services.vector_store import CodeVectorStore


class FakeEmbedder:
    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[float(len(t)), 1.0] for t in texts]


def _issue(line: int = 1) -> Issue:
    return Issue(
        tool="radon",
        rule_id="C901",
        category=IssueCategory.COMPLEXITY,
        severity=IssueSeverity.HIGH,
        file_path="demo.py",
        line=line,
        message="too complex",
    )


def _suggestion(line: int = 1) -> RefactorSuggestion:
    return RefactorSuggestion(
        issue=_issue(line),
        explanation="Simplify.",
        suggested_code="pass",
        unified_diff="",
    )


@pytest.fixture(params=["memory", "sql"])
def store(request: pytest.FixtureRequest) -> JobStore:
    if request.param == "memory":
        return InMemoryJobStore()
    return SqlJobStore("sqlite://")


def test_create_and_get_roundtrip(store: JobStore) -> None:
    job = store.create()

    fetched = store.get(job.job_id)

    assert fetched is not None
    assert fetched.status == JobStatus.PENDING
    assert fetched.progress_done == 0
    assert store.get("missing") is None


def test_update_only_changes_provided_fields(store: JobStore) -> None:
    job = store.create()
    partial = AnalysisReport(
        target="demo", total_chunks=1, total_issues=1, issues=[_issue()], suggestions=[]
    )

    store.update(job.job_id, status=JobStatus.RUNNING)
    store.update(job.job_id, report=partial, progress_total=3)

    fetched = store.get(job.job_id)
    assert fetched is not None
    assert fetched.status == JobStatus.RUNNING
    assert fetched.progress_total == 3
    assert fetched.report is not None
    assert fetched.report.total_issues == 1


def test_record_progress_appends_suggestions_incrementally(store: JobStore) -> None:
    job = store.create()
    partial = AnalysisReport(
        target="demo", total_chunks=1, total_issues=2, issues=[_issue(1), _issue(2)]
    )
    store.update(job.job_id, status=JobStatus.RUNNING, report=partial, progress_total=2)

    store.record_progress(job.job_id, 1, 2, _suggestion(1))
    first = store.get(job.job_id)
    store.record_progress(job.job_id, 2, 2, None)  # a failed LLM call still advances progress
    second = store.get(job.job_id)

    assert first is not None
    assert first.report is not None
    assert (first.progress_done, len(first.report.suggestions)) == (1, 1)
    assert second is not None
    assert second.report is not None
    assert (second.progress_done, len(second.report.suggestions)) == (2, 1)


def test_failed_job_keeps_partial_report(store: JobStore) -> None:
    job = store.create()
    partial = AnalysisReport(target="demo", total_chunks=1, total_issues=1, issues=[_issue()])
    store.update(job.job_id, report=partial)

    store.update(job.job_id, status=JobStatus.FAILED, error="boom")

    fetched = store.get(job.job_id)
    assert fetched is not None
    assert fetched.status == JobStatus.FAILED
    assert fetched.error == "boom"
    assert fetched.report is not None


def test_sql_store_persists_across_instances(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'jobs.db'}"
    first = SqlJobStore(url)
    job = first.create()
    first.update(job.job_id, status=JobStatus.COMPLETED)

    restarted = SqlJobStore(url)  # simulates an API restart

    fetched = restarted.get(job.job_id)
    assert fetched is not None
    assert fetched.status == JobStatus.COMPLETED


def test_create_job_store_selects_backend(tmp_path: Path) -> None:
    assert isinstance(create_job_store(get_settings().model_copy(update={"database_url": None})),
                      InMemoryJobStore)
    sql_settings = get_settings().model_copy(
        update={"database_url": f"sqlite:///{tmp_path / 'x.db'}"}
    )
    assert isinstance(create_job_store(sql_settings), SqlJobStore)


def test_pipeline_publishes_partial_results_as_they_finish(tmp_path: Path) -> None:
    (tmp_path / "demo.py").write_text(
        "def risky(a, b, c, d, e, f):\n"
        "    if a:\n        return 1\n    if b:\n        return 2\n"
        "    if c:\n        return 3\n    if d:\n        return 4\n"
        "    if e:\n        return 5\n    if f:\n        return 6\n    return 0\n",
        encoding="utf-8",
    )
    calls = {"n": 0}

    def chat_handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(
            200,
            json={"message": {"content": '{"explanation": "ok", "refactored_code": "pass"}'}},
        )

    pipeline = AnalysisPipeline(
        settings=get_settings(),
        vector_store=CodeVectorStore(embedder=FakeEmbedder(), persist_dir=None),
        advisor=OllamaAdvisor(client=httpx.Client(transport=httpx.MockTransport(chat_handler))),
    )
    store = InMemoryJobStore()
    job = store.create()
    seen: list[tuple[int, int, int]] = []  # (progress_done, progress_total, suggestions so far)

    original = store.record_progress

    def spy(job_id: str, done: int, total: int, suggestion: RefactorSuggestion | None = None):
        original(job_id, done, total, suggestion)
        current = store.get(job_id)
        assert current is not None
        assert current.report is not None
        suggestions_so_far = len(current.report.suggestions)
        seen.append((current.progress_done, current.progress_total, suggestions_so_far))

    store.record_progress = spy  # type: ignore[method-assign]

    execute_analysis_job(
        job.job_id,
        AnalyzeRequest(local_path=str(tmp_path), min_complexity=6, max_issues=2),
        get_settings(),
        store,
        pipeline,
    )

    final = store.get(job.job_id)
    assert final is not None
    assert final.status == JobStatus.COMPLETED
    assert seen, "expected incremental progress updates"
    assert seen[0][2] == 1, "first suggestion must be visible before the job finishes"
    assert seen[-1][0] == seen[-1][1]
