"""Wiring helpers shared by the API process and the Celery worker."""

from app.config import Settings
from app.services.llm_advisor import LLMAdvisor, OllamaAdvisor, OpenAICompatibleAdvisor
from app.services.pipeline import AnalysisPipeline
from app.services.vector_store import CodeVectorStore, OllamaEmbedder


def build_advisor(cfg: Settings) -> LLMAdvisor:
    """Create the configured LLM advisor (local Ollama or an OpenAI-compatible API)."""
    if cfg.llm_provider == "openai_compatible":
        cfg.validate_runtime()
        assert cfg.llm_base_url and cfg.llm_model  # guaranteed by validate_runtime
        return OpenAICompatibleAdvisor(
            base_url=cfg.llm_base_url,
            model=cfg.llm_model,
            api_key=cfg.llm_api_key.get_secret_value() if cfg.llm_api_key else None,
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    return OllamaAdvisor(
        base_url=cfg.ollama_base_url,
        model=cfg.ollama_chat_model,
        timeout_seconds=cfg.ollama_timeout_seconds,
    )


def build_pipeline(cfg: Settings) -> AnalysisPipeline:
    """Build the default AnalysisPipeline wired to ChromaDB and Ollama."""
    embedder = OllamaEmbedder(
        base_url=cfg.ollama_base_url,
        model=cfg.ollama_embed_model,
        timeout_seconds=cfg.ollama_timeout_seconds,
    )
    vector_store = CodeVectorStore(embedder=embedder, persist_dir=cfg.chroma_persist_dir)
    return AnalysisPipeline(
        settings=cfg,
        vector_store=vector_store,
        advisor=build_advisor(cfg),
    )
