import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status

from app.config import Settings, get_settings
from app.models.schemas import AnalyzeRequest, JobResponse, JobStatus, ServerConfig
from app.services.factory import build_pipeline
from app.services.job_store import JobStore
from app.services.pipeline import AnalysisPipeline, execute_analysis_job
from app.services.report_formatter import format_report_markdown
from app.worker import run_analysis

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["analysis"])


def get_job_store(request: Request) -> JobStore:
    """Return the application-scoped JobStore."""
    return request.app.state.job_store


def get_pipeline(cfg: Annotated[Settings, Depends(get_settings)]) -> AnalysisPipeline:
    """Build the default AnalysisPipeline wired to local ChromaDB and Ollama."""
    return build_pipeline(cfg)


@router.get("/config")
def get_server_config(cfg: Annotated[Settings, Depends(get_settings)]) -> ServerConfig:
    """Limits and defaults the UI adapts to, e.g. hiding local paths on a public server."""
    return ServerConfig(
        allow_local_path=cfg.allow_local_path,
        max_issues=cfg.max_issues_for_llm,
        max_python_files=cfg.max_python_files,
        demo_repo_url=cfg.demo_repo_url,
    )


@router.post("/analyze", status_code=status.HTTP_202_ACCEPTED)
def start_analysis(
    payload: AnalyzeRequest,
    background_tasks: BackgroundTasks,
    cfg: Annotated[Settings, Depends(get_settings)],
    job_store: Annotated[JobStore, Depends(get_job_store)],
    pipeline: Annotated[AnalysisPipeline, Depends(get_pipeline)],
) -> JobResponse:
    """Queue a repository analysis job and return its tracking ID."""
    if payload.local_path and not cfg.allow_local_path:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Analyzing local paths is disabled on this server. Provide a repo_url.",
        )
    job = job_store.create_if_capacity(cfg.max_active_jobs)
    if job is None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="The server is busy with another analysis. Please try again in a few minutes.",
            headers={"Retry-After": "60"},
        )
    if cfg.redis_url:
        try:
            run_analysis.apply_async(
                args=[job.job_id, payload.model_dump()],
                queue=cfg.celery_queue,
            )
        except Exception as exc:
            logger.exception("Could not enqueue job %s", job.job_id)
            job_store.update(
                job.job_id,
                status=JobStatus.FAILED,
                error="Could not enqueue the job: the task queue is unavailable.",
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Job queue is unavailable. Please try again shortly.",
            ) from exc
    else:
        background_tasks.add_task(
            execute_analysis_job,
            job.job_id,
            payload,
            cfg,
            job_store,
            pipeline,
        )
    return job


@router.get("/jobs/{job_id}")
def get_job_status(
    job_id: str,
    job_store: Annotated[JobStore, Depends(get_job_store)],
) -> JobResponse:
    """Fetch the current status and report for an analysis job."""
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    return job

@router.get("/jobs/{job_id}/report.md")
def export_job_markdown(
    job_id: str,
    job_store: Annotated[JobStore, Depends(get_job_store)],
) -> Response:
    """Export a completed analysis report as a downloadable Markdown file."""
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    if job.status != JobStatus.COMPLETED or job.report is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Report not available while job status is '{job.status.value}'.",
        )

    markdown = format_report_markdown(job.report)
    filename = f"{job.report.target}-report.md"
    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )