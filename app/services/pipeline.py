import logging
from pathlib import Path
from threading import Lock
from uuid import uuid4

from app.config import Settings
from app.models.schemas import (
    AnalysisReport,
    AnalyzeRequest,
    JobResponse,
    JobStatus,
    RefactorSuggestion,
)
from app.services.chunker import chunk_directory
from app.services.llm_advisor import OllamaAdvisor
from app.services.repo_loader import resolve_target
from app.services.static_analyzer import analyze_directory
from app.services.vector_store import CodeVectorStore

logger = logging.getLogger(__name__)


class JobStore:
    """Thread-safe in-memory store for analysis job state."""

    def __init__(self) -> None:
        self._jobs: dict[str, JobResponse] = {}
        self._lock = Lock()

    def create(self) -> JobResponse:
        """Create and store a new pending job."""
        job = JobResponse(job_id=uuid4().hex, status=JobStatus.PENDING)
        with self._lock:
            self._jobs[job.job_id] = job
        return job

    def get(self, job_id: str) -> JobResponse | None:
        """Fetch a job by ID, or None if missing."""
        with self._lock:
            return self._jobs.get(job_id)

    def update(
        self,
        job_id: str,
        *,
        status: JobStatus,
        error: str | None = None,
        report: AnalysisReport | None = None,
    ) -> None:
        """Update an existing job's status and result."""
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id] = JobResponse(
                    job_id=job_id,
                    status=status,
                    error=error,
                    report=report,
                )


class AnalysisPipeline:
    """Coordinates static analysis, chunking, Chroma indexing, and Ollama RAG."""

    def __init__(
        self,
        settings: Settings,
        vector_store: CodeVectorStore,
        advisor: OllamaAdvisor,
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
    ) -> AnalysisReport:
        """Run the full analysis and RAG pipeline on a directory."""
        issues = analyze_directory(target_dir, min_complexity=min_complexity)
        chunks = chunk_directory(target_dir, max_chunk_lines=self.settings.max_chunk_lines)
        self.vector_store.index_chunks(collection_name, chunks)

        issue_limit = max_issues if max_issues is not None else self.settings.max_issues_for_llm
        target_issues = issues[:issue_limit]
        contexts = [
             self.vector_store.query_for_issue(
                 collection_name,
                 issue,
                 top_k=self.settings.top_k_context,
             )
             for issue in target_issues
        ]

        suggestions: list[RefactorSuggestion] = []
        for issue, context in zip(target_issues, contexts, strict=True):
            try:
                suggestions.append(self.advisor.suggest_refactor(issue, context))
            except Exception as exc:
                logger.warning("LLM suggestion failed for %s:%s: %s", issue.file_path, issue.line, exc)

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
) -> None:
    """Background worker entrypoint that runs a queued analysis job."""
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
        report = pipeline.analyze_path(
            target_dir=target.path,
            display_name=target.display_name,
            collection_name=f"{target.display_name}_{job_id[:8]}",
            min_complexity=request.min_complexity,
            max_issues=request.max_issues,
        )
        job_store.update(job_id, status=JobStatus.COMPLETED, report=report)
    except Exception as exc:
        logger.exception("Analysis job %s failed", job_id)
        job_store.update(job_id, status=JobStatus.FAILED, error=str(exc))
    finally:
        if target is not None:
            target.cleanup() 