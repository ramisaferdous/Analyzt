"""Wiring helpers shared by the API process and the Celery worker."""

from app.config import Settings
from app.services.llm_advisor import LLMAdvisor, OllamaAdvisor, OpenAICompatibleAdvisor
from app.services.pipeline import AnalysisPipeline
from app.services.vector_store import (
    CodeVectorStore,
    Embedder,
    OllamaEmbedder,
    OpenAICompatibleEmbedder,
)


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
            max_tokens=cfg.llm_max_tokens,
            reasoning_effort=cfg.llm_reasoning_effort or None,
        )
    return OllamaAdvisor(
        base_url=cfg.ollama_base_url,
        model=cfg.ollama_chat_model,
        timeout_seconds=cfg.ollama_timeout_seconds,
    )


def build_embedder(cfg: Settings) -> Embedder:
    """Create the configured embedder (local Ollama or an OpenAI-compatible API)."""
    if cfg.embed_provider == "openai_compatible":
        cfg.validate_runtime()
        base_url = cfg.embed_base_url or cfg.llm_base_url
        api_key = cfg.embed_api_key or cfg.llm_api_key
        assert base_url and cfg.embed_model  # guaranteed by validate_runtime
        return OpenAICompatibleEmbedder(
            base_url=base_url,
            model=cfg.embed_model,
            api_key=api_key.get_secret_value() if api_key else None,
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    return OllamaEmbedder(
        base_url=cfg.ollama_base_url,
        model=cfg.ollama_embed_model,
        timeout_seconds=cfg.ollama_timeout_seconds,
    )


def build_pipeline(cfg: Settings) -> AnalysisPipeline:
    """Build the default AnalysisPipeline wired to ChromaDB and the configured providers."""
    embedder = build_embedder(cfg)
    vector_store = CodeVectorStore(embedder=embedder, persist_dir=cfg.chroma_persist_dir)
    return AnalysisPipeline(
        settings=cfg,
        vector_store=vector_store,
        advisor=build_advisor(cfg),
    )
