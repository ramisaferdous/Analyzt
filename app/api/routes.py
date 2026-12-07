from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status

from app.config import Settings, get_settings
from app.models.schemas import AnalyzeRequest, JobResponse
from app.services.llm_advisor import OllamaAdvisor
from app.services.pipeline import AnalysisPipeline, JobStore, execute_analysis_job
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