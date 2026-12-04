from typing import Annotated

from fastapi import Depends, FastAPI

from app.config import Settings, get_settings


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        debug=settings.debug,
    )

    @app.get("/health", tags=["system"])
    def health_check(
        cfg: Annotated[Settings, Depends(get_settings)],
    ) -> dict[str, str]:
        return {
            "status": "ok",
            "app": cfg.app_name,
            "env": cfg.app_env,
            "ollama_base_url": cfg.ollama_base_url,
        }

    return app


app = create_app()
