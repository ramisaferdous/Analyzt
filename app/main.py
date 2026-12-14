from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as analysis_router
from app.config import Settings, get_settings
from app.services.job_store import create_job_store


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    settings.validate_runtime()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        debug=settings.debug,
    )
    app.state.job_store = create_job_store(settings)
    app.include_router(analysis_router)

    @app.get("/health", tags=["system"])
    def health_check(
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> dict[str, str]:
        return {
            "status": "ok",
            "app": cfg.app_name,
            "env": cfg.app_env,
            "ollama_base_url": cfg.ollama_base_url,
            "llm_provider": cfg.llm_provider,
            "llm_model": cfg.ollama_chat_model if cfg.llm_provider == "ollama" else cfg.llm_model,
            "embed_provider": cfg.embed_provider,
            "embed_model": (
                cfg.ollama_embed_model if cfg.embed_provider == "ollama" else cfg.embed_model
            ),
            "job_store": "sql" if cfg.database_url else "memory",
            "job_runner": "celery" if cfg.redis_url else "in-process",
        }

    if settings.frontend_dist_dir:
        dist = Path(settings.frontend_dist_dir)
        if not (dist / "index.html").is_file():
            raise RuntimeError(f"FRONTEND_DIST_DIR has no index.html: {dist}")
        # Mounted last so /api, /health and /docs keep priority over static files.
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")

    return app


app = create_app()