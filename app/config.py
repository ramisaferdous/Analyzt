from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.services.targeting import parse_rule_list


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    app_name: str = "Analyzt AI"
    app_env: str = "development"
    debug: bool = True
    log_level: str = "INFO"

    work_dir: str = "./data/repos"
    # Built React app (frontend/dist) to serve from "/" so one service hosts UI and API.
    # Leave unset in development, where Vite or nginx serves the frontend.
    frontend_dist_dir: str | None = None
    chroma_persist_dir: str = "./data/chroma_db"

    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "llama3.2"
    ollama_embed_model: str = "nomic-embed-text"
    ollama_timeout_seconds: int = 120

    # Chat model used for suggestions. "ollama" runs locally; "openai_compatible" calls any
    # OpenAI-style API (OpenAI, Gemini's compatible endpoint, Groq, OpenRouter, vLLM, ...).
    llm_provider: Literal["ollama", "openai_compatible"] = "ollama"
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    llm_timeout_seconds: int = 60
    # Reply budget per suggestion. Thinking models (Gemini 3+, OpenAI o-series/GPT-5) spend part
    # of it on hidden reasoning, so keep it well above the answer's length.
    llm_max_tokens: int = 2048
    # Optional OpenAI-style reasoning_effort ("minimal", "low", "medium", "high"). "low" keeps
    # thinking models from using the whole budget before they answer. Unset: provider default.
    llm_reasoning_effort: str | None = None

    # Embeddings for code search. "ollama" uses OLLAMA_EMBED_MODEL; "openai_compatible" calls an
    # OpenAI-style /embeddings API. EMBED_BASE_URL and EMBED_API_KEY fall back to LLM_BASE_URL and
    # LLM_API_KEY, so a single Gemini key can serve both chat and embeddings.
    embed_provider: Literal["ollama", "openai_compatible"] = "ollama"
    embed_base_url: str | None = None
    embed_model: str | None = None
    embed_api_key: SecretStr | None = None

    max_chunk_lines: int = 80
    top_k_context: int = 4
    max_issues_for_llm: int = 15

    # Findings that are not worth an LLM call (still listed in the report). Comma-separated pylint
    # IDs or names: C0301 line-too-long, C0303 trailing-whitespace, C0304 missing-final-newline,
    # C0305 trailing-newlines.
    llm_skip_rules: str = "C0301,C0303,C0304,C0305"
    # Extra findings from the same function that one prompt may carry.
    llm_max_related_issues: int = 4
    clone_timeout_seconds: int = 60
    # Raise on slow hosts: pylint is the slowest analyzer (about 10x slower on a 0.1 CPU plan).
    pylint_timeout_seconds: int = 60
    # Reject repositories with more Python files than this, with a clear error (0 = no limit).
    max_python_files: int = 0

    # Analyzing arbitrary server paths is only safe on a developer machine.
    # Set ALLOW_LOCAL_PATH=false for any publicly reachable deployment.
    allow_local_path: bool = True
    # Public GitHub repo the UI pre-fills on a public deployment (optional).
    demo_repo_url: str | None = None

    # Leave unset for the in-memory job store (local dev). Example for production:
    # postgresql+psycopg://user:password@postgres:5432/analyzt
    database_url: str | None = None

    # Setting REDIS_URL sends jobs to a Celery worker (requires DATABASE_URL so the API and
    # worker share job state). Leave unset to run jobs inside the API process.
    redis_url: str | None = None
    celery_queue: str = "analysis"
    job_timeout_seconds: int = 900

    # Public deployments: answer HTTP 429 while this many jobs are pending or running
    # (0 = no limit). One analysis peaks around 400 MB, so a 512 MB instance needs 1.
    max_active_jobs: int = 0
    # In-memory job store only: how many jobs to keep before the oldest finished ones are dropped.
    max_stored_jobs: int = 200

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def llm_skip_rule_set(self) -> frozenset[str]:
        return parse_rule_list(self.llm_skip_rules)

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
        if self.embed_provider == "openai_compatible" and not (
            (self.embed_base_url or self.llm_base_url) and self.embed_model
        ):
            raise RuntimeError(
                "EMBED_PROVIDER=openai_compatible requires EMBED_MODEL and EMBED_BASE_URL "
                "(or LLM_BASE_URL)."
            )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
