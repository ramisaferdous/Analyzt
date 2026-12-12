"""Celery application and task that run analysis jobs outside the API process.

Start a worker with:
    celery -A app.worker.celery_app worker -Q analysis --concurrency=1
"""

from functools import lru_cache

from celery import Celery

from app.config import get_settings
from app.models.schemas import AnalyzeRequest
from app.services.factory import build_pipeline
from app.services.job_store import JobStore, create_job_store
from app.services.pipeline import TRANSIENT_ERRORS, AnalysisPipeline, execute_analysis_job

settings = get_settings()

celery_app = Celery("analyzt", broker=settings.redis_url or "memory://")
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    # Job state lives in the database, so Celery's result backend is not needed.
    task_ignore_result=True,
    # Long LLM jobs: take one at a time, and re-deliver if a worker dies mid-job.
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_default_queue=settings.celery_queue,
    task_routes={"app.worker.run_analysis": {"queue": settings.celery_queue}},
    task_soft_time_limit=settings.job_timeout_seconds,
    task_time_limit=settings.job_timeout_seconds + 60,
    broker_connection_retry_on_startup=True,
    # Must be longer than the hard time limit, or Redis re-delivers still-running jobs.
    broker_transport_options={"visibility_timeout": max(3600, settings.job_timeout_seconds + 300)},
    task_publish_retry_policy={
        "max_retries": 2,
        "interval_start": 0,
        "interval_step": 0.2,
        "interval_max": 1,
    },
)


@lru_cache
def _job_store() -> JobStore:
    """Created lazily so each worker process opens its own database connections."""
    return create_job_store(settings)


@lru_cache
def _pipeline() -> AnalysisPipeline:
    return build_pipeline(settings)


@celery_app.task(
    name="app.worker.run_analysis",
    bind=True,
    autoretry_for=TRANSIENT_ERRORS,
    retry_backoff=True,
    retry_backoff_max=60,
    retry_jitter=True,
    max_retries=2,
)
def run_analysis(self, job_id: str, request_data: dict) -> None:
    """Run one analysis job. Connection errors to Ollama are retried with backoff."""
    final_attempt = self.request.retries >= self.max_retries
    execute_analysis_job(
        job_id,
        AnalyzeRequest.model_validate(request_data),
        settings,
        _job_store(),
        _pipeline(),
        # On the last attempt, record the failure instead of re-raising for another retry.
        raise_transient=not final_attempt,
    )
