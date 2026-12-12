from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status

from app.config import Settings, get_settings
from app.models.schemas import AnalyzeRequest, JobResponse, JobStatus
from app.services.job_store import JobStore
from app.services.llm_advisor import OllamaAdvisor
from app.services.pipeline import AnalysisPipeline, execute_analysis_job
from app.services.report_formatter import format_report_markdown
from app.services.vector_store import CodeVectorStore, OllamaEmbedder

router = APIRouter(prefix="/api/v1", tags=["analysis"])


def get_job_store(request: Request) -> JobStore:
    """Return the application-scoped JobStore."""
    return request.app.state.job_store


def get_pipeline(cfg: Annotated[Settings, Depends(get_settings)]) -> AnalysisPipeline:
    """Build the default AnalysisPipeline wired to local ChromaDB and Ollama."""
    embedder = OllamaEmbedder(
        base_url=cfg.ollama_base_url,
        model=cfg.ollama_embed_model,
        timeout_seconds=cfg.ollama_timeout_seconds,
    )
    vector_store = CodeVectorStore(embedder=embedder, persist_dir=cfg.chroma_persist_dir)
    advisor = OllamaAdvisor(
        base_url=cfg.ollama_base_url,
        model=cfg.ollama_chat_model,
        timeout_seconds=cfg.ollama_timeout_seconds,
    )
    return AnalysisPipeline(settings=cfg, vector_store=vector_store, advisor=advisor)


@router.post(
    "/analyze",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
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
    job = job_store.create()
    background_tasks.add_task(
        execute_analysis_job,
        job.job_id,
        payload,
        cfg,
        job_store,
        pipeline,
    )
    return job


@router.get("/jobs/{job_id}", response_model=JobResponse)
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