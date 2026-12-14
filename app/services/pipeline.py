import logging
from collections.abc import Callable
from pathlib import Path

import httpx

from app.config import Settings
from app.models.schemas import (
    AnalysisReport,
    AnalyzeRequest,
    JobStatus,
    RefactorSuggestion,
)
from app.services.chunker import chunk_directory
from app.services.job_store import JobStore
from app.services.llm_advisor import LLMAdvisor
from app.services.repo_loader import resolve_target
from app.services.static_analyzer import analyze_directory, discover_python_files
from app.services.targeting import select_llm_targets
from app.services.vector_store import CodeVectorStore

logger = logging.getLogger(__name__)

# Network failures talking to Ollama are worth retrying; everything else is a real failure.
TRANSIENT_ERRORS: tuple[type[Exception], ...] = (httpx.TransportError,)

# Called once static analysis and indexing finish: (report without suggestions, planned LLM count).
StaticDoneCallback = Callable[[AnalysisReport, int], None]
# Called after each LLM attempt: (attempted so far, planned total, suggestion or None on failure).
ProgressCallback = Callable[[int, int, RefactorSuggestion | None], None]


class AnalysisPipeline:
    """Coordinates static analysis, chunking, Chroma indexing, and Ollama RAG."""

    def __init__(
        self,
        settings: Settings,
        vector_store: CodeVectorStore,
        advisor: LLMAdvisor,
    ) -> None:
        self.settings = settings
        self.vector_store = vector_store
        self.advisor = advisor

    def analyze_path(
        self,
        target_dir: Path,
        display_name: str,
        collection_name: str,
        min_complexity: int = 6,
        max_issues: int | None = None,
        on_static_done: StaticDoneCallback | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> AnalysisReport:
        """Run the full analysis and RAG pipeline on a directory.

        Optional callbacks let callers publish partial results: all findings are available as
        soon as static analysis ends, and each suggestion is reported the moment it finishes.
        """
        self._check_size(target_dir)
        try:
            return self._analyze(
                target_dir,
                display_name,
                collection_name,
                min_complexity,
                max_issues,
                on_static_done,
                on_progress,
            )
        finally:
            self.vector_store.drop_collection(collection_name)

    def _check_size(self, target_dir: Path) -> None:
        """Refuse repositories above MAX_PYTHON_FILES before any expensive work starts."""
        limit = self.settings.max_python_files
        if limit <= 0:
            return
        count = len(discover_python_files(target_dir.resolve()))
        if count > limit:
            raise ValueError(
                f"This repository has {count} Python files; this server analyzes at most "
                f"{limit}. Please try a smaller repository."
            )

    def _analyze(
        self,
        target_dir: Path,
        display_name: str,
        collection_name: str,
        min_complexity: int,
        max_issues: int | None,
        on_static_done: StaticDoneCallback | None,
        on_progress: ProgressCallback | None,
    ) -> AnalysisReport:
        issues = analyze_directory(
            target_dir,
            min_complexity=min_complexity,
            pylint_timeout_seconds=self.settings.pylint_timeout_seconds,
        )
        chunks = chunk_directory(target_dir, max_chunk_lines=self.settings.max_chunk_lines)
        self.vector_store.index_chunks(collection_name, chunks)

        # MAX_ISSUES_FOR_LLM is a server-side ceiling: a request may ask for fewer calls, not more.
        issue_limit = self.settings.max_issues_for_llm
        if max_issues is not None:
            issue_limit = min(max_issues, issue_limit)
        groups = select_llm_targets(
            issues,
            chunks,
            skip_rules=self.settings.llm_skip_rule_set,
            max_groups=issue_limit,
            max_related=self.settings.llm_max_related_issues,
        )
        total = len(groups)

        if on_static_done is not None:
            on_static_done(
                AnalysisReport(
                    target=display_name,
                    total_chunks=len(chunks),
                    total_issues=len(issues),
                    issues=issues,
                    suggestions=[],
                ),
                total,
            )

        suggestions: list[RefactorSuggestion] = []
        for attempted, group in enumerate(groups, start=1):
            issue = group.primary
            suggestion: RefactorSuggestion | None = None
            try:
                context = self.vector_store.query_for_issue(
                    collection_name,
                    issue,
                    top_k=self.settings.top_k_context,
                )
                suggestion = self.advisor.suggest_refactor(issue, context, group.related)
                suggestions.append(suggestion)
            except Exception as exc:
                logger.warning(
                    "LLM suggestion failed for %s:%s: %s", issue.file_path, issue.line, exc
                )
            if on_progress is not None:
                on_progress(attempted, total, suggestion)

        return AnalysisReport(
            target=display_name,
            total_chunks=len(chunks),
            total_issues=len(issues),
            issues=issues,
            suggestions=suggestions,
        )


def execute_analysis_job(
    job_id: str,
    request: AnalyzeRequest,
    settings: Settings,
    job_store: JobStore,
    pipeline: AnalysisPipeline,
    raise_transient: bool = False,
) -> None:
    """Run a queued analysis job, recording success or failure on the job.

    With raise_transient=True, transient network errors are re-raised (job left RUNNING) so a
    task queue can retry; otherwise every error marks the job FAILED.
    """
    job_store.update(job_id, status=JobStatus.RUNNING)
    target = None
    try:
        target = resolve_target(
            repo_url=request.repo_url,
            local_path=request.local_path,
            work_dir=Path(settings.work_dir),
            job_id=job_id,
            clone_timeout_seconds=settings.clone_timeout_seconds,
        )

        def publish_findings(partial: AnalysisReport, planned: int) -> None:
            job_store.update(job_id, report=partial, progress_total=planned)

        def publish_progress(done: int, total: int, suggestion: RefactorSuggestion | None) -> None:
            job_store.record_progress(job_id, done, total, suggestion)

        report = pipeline.analyze_path(
            target_dir=target.path,
            display_name=target.display_name,
            collection_name=f"{target.display_name}_{job_id[:8]}",
            min_complexity=request.min_complexity,
            max_issues=request.max_issues,
            on_static_done=publish_findings,
            on_progress=publish_progress,
        )
        job_store.update(job_id, status=JobStatus.COMPLETED, report=report)
    except Exception as exc:
        if raise_transient and isinstance(exc, TRANSIENT_ERRORS):
            logger.warning("Job %s hit a transient error, will retry: %s", job_id, exc)
            raise
        logger.exception("Analysis job %s failed", job_id)
        job_store.update(job_id, status=JobStatus.FAILED, error=str(exc))
    finally:
        if target is not None:
            target.cleanup()
