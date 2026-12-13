from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    app_name: str = "Analyzt AI"
    app_env: str = "development"
    debug: bool = True
    log_level: str = "INFO"

    work_dir: str = "./data/repos"
    chroma_persist_dir: str = "./data/chroma_db"

    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "llama3.2"
    ollama_embed_model: str = "nomic-embed-text"
    ollama_timeout_seconds: int = 120

    # Chat model used for suggestions. "ollama" runs locally; "openai_compatible" calls any
    # OpenAI-style API (OpenAI, Gemini's compatible endpoint, Groq, OpenRouter, vLLM, ...).
    # Embeddings still use Ollama (OLLAMA_EMBED_MODEL) in both modes.
    llm_provider: Literal["ollama", "openai_compatible"] = "ollama"
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    llm_timeout_seconds: int = 60

    max_chunk_lines: int = 80
    top_k_context: int = 4
    max_issues_for_llm: int = 15
    clone_timeout_seconds: int = 60

    # Analyzing arbitrary server paths is only safe on a developer machine.
    # Set ALLOW_LOCAL_PATH=false for any publicly reachable deployment.
    allow_local_path: bool = True

    # Leave unset for the in-memory job store (local dev). Example for production:
    # postgresql+psycopg://user:password@postgres:5432/analyzt
    database_url: str | None = None

    # Setting REDIS_URL sends jobs to a Celery worker (requires DATABASE_URL so the API and
    # worker share job state). Leave unset to run jobs inside the API process.
    redis_url: str | None = None
    celery_queue: str = "analysis"
    job_timeout_seconds: int = 900

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def validate_runtime(self) -> None:
        """Fail fast on configuration that cannot work, instead of failing on the first job."""
        if self.redis_url and not self.database_url:
            raise RuntimeError(
                "REDIS_URL requires DATABASE_URL: the API and the worker must share job state."
            )
        if self.llm_provider == "openai_compatible" and not (self.llm_base_url and self.llm_model):
            raise RuntimeError(
                "LLM_PROVIDER=openai_compatible requires LLM_BASE_URL and LLM_MODEL."
            )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
