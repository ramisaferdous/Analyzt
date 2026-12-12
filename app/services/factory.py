"""Wiring helpers shared by the API process and the Celery worker."""

from app.config import Settings
from app.services.llm_advisor import OllamaAdvisor
from app.services.pipeline import AnalysisPipeline
from app.services.vector_store import CodeVectorStore, OllamaEmbedder


def build_pipeline(cfg: Settings) -> AnalysisPipeline:
    """Build the default AnalysisPipeline wired to ChromaDB and Ollama."""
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
