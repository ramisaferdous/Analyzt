"""Job state storage: an in-memory implementation and a SQL-backed one."""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from threading import Lock
from uuid import uuid4

from sqlalchemy import JSON, DateTime, Integer, String, Text, create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings
from app.models.schemas import AnalysisReport, JobResponse, JobStatus, RefactorSuggestion


class JobStore(ABC):
    """Interface for persisting the lifecycle and results of analysis jobs."""

    @abstractmethod
    def create(self) -> JobResponse:
        """Create and store a new pending job."""

    @abstractmethod
    def get(self, job_id: str) -> JobResponse | None:
        """Fetch a job by ID, or None if missing."""

    @abstractmethod
    def update(
        self,
        job_id: str,
        *,
        status: JobStatus | None = None,
        error: str | None = None,
        report: AnalysisReport | None = None,
        progress_total: int | None = None,
    ) -> None:
        """Update the provided fields of an existing job; omitted fields are kept."""

    @abstractmethod
    def record_progress(
        self,
        job_id: str,
        done: int,
        total: int,
        suggestion: RefactorSuggestion | None = None,
    ) -> None:
        """Record progress and append a finished suggestion to the job's partial report."""


def _merge_progress(
    job: JobResponse,
    done: int,
    total: int,
    suggestion: RefactorSuggestion | None,
) -> JobResponse:
    report = job.report
    if suggestion is not None and report is not None:
        report = report.model_copy(update={"suggestions": [*report.suggestions, suggestion]})
    return job.model_copy(
        update={"progress_done": done, "progress_total": total, "report": report}
    )


class InMemoryJobStore(JobStore):
    """Thread-safe in-process store. State is lost on restart (fine for local dev)."""

    def __init__(self) -> None:
        self._jobs: dict[str, JobResponse] = {}
        self._lock = Lock()

    def create(self) -> JobResponse:
        job = JobResponse(job_id=uuid4().hex, status=JobStatus.PENDING)
        with self._lock:
            self._jobs[job.job_id] = job
        return job

    def get(self, job_id: str) -> JobResponse | None:
        with self._lock:
            return self._jobs.get(job_id)

    def update(
        self,
        job_id: str,
        *,
        status: JobStatus | None = None,
        error: str | None = None,
        report: AnalysisReport | None = None,
        progress_total: int | None = None,
    ) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            changes: dict[str, object] = {}
            if status is not None:
                changes["status"] = status
            if error is not None:
                changes["error"] = error
            if report is not None:
                changes["report"] = report
            if progress_total is not None:
                changes["progress_total"] = progress_total
            self._jobs[job_id] = job.model_copy(update=changes)

    def record_progress(
        self,
        job_id: str,
        done: int,
        total: int,
        suggestion: RefactorSuggestion | None = None,
    ) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                self._jobs[job_id] = _merge_progress(job, done, total, suggestion)


class _Base(DeclarativeBase):
    pass


class JobRow(_Base):
    """Database row for one analysis job."""

    __tablename__ = "analysis_jobs"

    job_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    progress_done: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    progress_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )


def _row_to_job(row: JobRow) -> JobResponse:
    return JobResponse(
        job_id=row.job_id,
        status=JobStatus(row.status),
        error=row.error,
        report=AnalysisReport.model_validate(row.report) if row.report else None,
        progress_done=row.progress_done,
        progress_total=row.progress_total,
    )


class SqlJobStore(JobStore):
    """SQLAlchemy-backed store; works with PostgreSQL in production and SQLite in tests."""

    def __init__(self, database_url: str) -> None:
        url = make_url(database_url)
        engine_kwargs: dict[str, object] = {}
        if url.get_backend_name() == "sqlite":
            engine_kwargs["connect_args"] = {"check_same_thread": False}
            if url.database in (None, "", ":memory:"):
                # One shared connection so an in-memory database survives across sessions.
                engine_kwargs["poolclass"] = StaticPool
        else:
            engine_kwargs["pool_pre_ping"] = True
        self._engine = create_engine(url, **engine_kwargs)
        self._sessions = sessionmaker(self._engine, expire_on_commit=False)
        self._init_schema()

    def _init_schema(self) -> None:
        """Create tables; tolerate the API and worker racing to do it on first boot."""
        try:
            _Base.metadata.create_all(self._engine)
        except (IntegrityError, DBAPIError):
            _Base.metadata.create_all(self._engine)  # the other process won; now a no-op

    def create(self) -> JobResponse:
        row = JobRow(job_id=uuid4().hex, status=JobStatus.PENDING.value)
        with self._sessions.begin() as session:
            session.add(row)
        return _row_to_job(row)

    def get(self, job_id: str) -> JobResponse | None:
        with self._sessions() as session:
            row = session.get(JobRow, job_id)
            return _row_to_job(row) if row is not None else None

    def update(
        self,
        job_id: str,
        *,
        status: JobStatus | None = None,
        error: str | None = None,
        report: AnalysisReport | None = None,
        progress_total: int | None = None,
    ) -> None:
        with self._sessions.begin() as session:
            row = self._locked(session, job_id)
            if row is None:
                return
            if status is not None:
                row.status = status.value
            if error is not None:
                row.error = error
            if report is not None:
                row.report = report.model_dump(mode="json")
            if progress_total is not None:
                row.progress_total = progress_total
            row.updated_at = datetime.now(timezone.utc)

    def record_progress(
        self,
        job_id: str,
        done: int,
        total: int,
        suggestion: RefactorSuggestion | None = None,
    ) -> None:
        with self._sessions.begin() as session:
            row = self._locked(session, job_id)
            if row is None:
                return
            merged = _merge_progress(_row_to_job(row), done, total, suggestion)
            row.progress_done = merged.progress_done
            row.progress_total = merged.progress_total
            row.report = merged.report.model_dump(mode="json") if merged.report else None
            row.updated_at = datetime.now(timezone.utc)

    @staticmethod
    def _locked(session: Session, job_id: str) -> JobRow | None:
        stmt = select(JobRow).where(JobRow.job_id == job_id).with_for_update()
        return session.execute(stmt).scalar_one_or_none()


def create_job_store(settings: Settings) -> JobStore:
    """Build the configured store: SQL when DATABASE_URL is set, otherwise in-memory."""
    if settings.database_url:
        return SqlJobStore(settings.database_url)
    return InMemoryJobStore()
