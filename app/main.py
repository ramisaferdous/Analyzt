from typing import Annotated

from fastapi import Depends, FastAPI

from app.api.routes import router as analysis_router
from app.config import Settings, get_settings
from app.services.job_store import create_job_store


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    if settings.redis_url and not settings.database_url:
        raise RuntimeError(
            "REDIS_URL requires DATABASE_URL: the API and the worker must share job state."
        )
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
            "job_store": "sql" if cfg.database_url else "memory",
            "job_runner": "celery" if cfg.redis_url else "in-process",
        }

    return app


app = create_app()