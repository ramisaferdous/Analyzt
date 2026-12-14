import hashlib
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import chromadb
import httpx
from chromadb.api import ClientAPI

from app.models.schemas import CodeChunk, Issue
from app.services.openai_http import OpenAIStyleClient

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    """Protocol for text embedding providers."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one embedding vector per input string."""


class OllamaEmbedder:
    """Fetches dense embeddings from a local Ollama server."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "nomic-embed-text",
        timeout_seconds: int = 120,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._client = client

    def embed(self, texts: list[str], batch_size: int = 16) -> list[list[float]]:
        """Batch-embed texts via Ollama's /api/embed endpoint."""
        if not texts:
            return []

        all_embeddings: list[list[float]] = []
        for start in range(0, len(texts), batch_size):
            batch = [t[:4000] for t in texts[start : start + batch_size]]
            payload = {"model": self.model, "input": batch, "keep_alive": 0}

            if self._client is not None:
                response = self._client.post(f"{self.base_url}/api/embed", json=payload)
            else:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    response = client.post(f"{self.base_url}/api/embed", json=payload)

            response.raise_for_status()
            data = response.json()
            embeddings = data.get("embeddings")
            if not isinstance(embeddings, list) or len(embeddings) != len(batch):
                raise ValueError("Unexpected response format from Ollama /api/embed")
            all_embeddings.extend(embeddings)

        return all_embeddings


class OpenAICompatibleEmbedder:
    """Fetches embeddings from any OpenAI-style /embeddings API (Gemini, OpenAI, ...)."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_seconds: int = 60,
        batch_size: int = 32,
        max_retries: int = 3,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.model = model
        self.batch_size = batch_size
        self._http = OpenAIStyleClient(
            base_url,
            api_key=api_key,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            client=client,
            sleep=sleep,
            label="Embeddings provider",
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed texts in batches, one request per batch, keeping input order."""
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = [t[:4000] for t in texts[start : start + self.batch_size]]
            data = self._http.post_json("embeddings", {"model": self.model, "input": batch})
            items = data.get("data") if isinstance(data, dict) else None
            if not isinstance(items, list) or len(items) != len(batch):
                raise ValueError("Unexpected response format from the embeddings provider.")
            ordered = sorted(items, key=lambda item: item.get("index", 0))
            vectors.extend(item["embedding"] for item in ordered)
        return vectors


def _sanitize_collection_name(name: str) -> str:
    """Build a unique 3-63 char Chroma collection name."""
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]

    prefix = re.sub(r"[^a-zA-Z0-9._-]", "_", name).strip("._-")
    if not prefix:
        prefix = "repo"
    # Reserve 13 chars for "_" + 12-char digest so total length stays <= 63.
    prefix = prefix[:50].rstrip("_-") or "repo"
    return f"{prefix}_{digest}"


class CodeVectorStore:
    """Stores and retrieves CodeChunk embeddings using ChromaDB."""

    def __init__(
        self,
        embedder: Embedder,
        persist_dir: str | Path | None = "./data/chroma_db",
    ) -> None:
        self.embedder = embedder
        self._persist_dir = persist_dir
        self._chroma: ClientAPI | None = None

    @property
    def _client(self) -> ClientAPI:
        """Open the Chroma client on first use (the API process may never need it)."""
        if self._chroma is None:
            if self._persist_dir is None:
                self._chroma = chromadb.EphemeralClient()
            else:
                path = Path(self._persist_dir)
                path.mkdir(parents=True, exist_ok=True)
                self._chroma = chromadb.PersistentClient(path=str(path))
        return self._chroma

    def drop_collection(self, collection_name: str) -> None:
        """Delete a collection. A job's index is only needed while that job runs."""
        try:
            self._client.delete_collection(_sanitize_collection_name(collection_name))
        except Exception as exc:  # already gone, or never created because indexing failed
            logger.debug("Could not drop collection %s: %s", collection_name, exc)

    def index_chunks(self, collection_name: str, chunks: list[CodeChunk]) -> int:
        """Embed and upsert code chunks into a Chroma collection."""
        if not chunks:
            return 0

        safe_name = _sanitize_collection_name(collection_name)
        collection = self._client.get_or_create_collection(name=safe_name)

        documents = [
            f"# File: {c.file_path} ({c.start_line}-{c.end_line}) "
            f"[{c.symbol or c.kind}]\n{c.content}"     
            for c in chunks
        ] 

        embeddings = self.embedder.embed(documents) #this turns code into numeric vectos(embedding)

        metadatas = [
            {
                "file_path": c.file_path,
                "start_line": c.start_line,
                "end_line": c.end_line,
                "symbol": c.symbol or "",
                "kind": c.kind,
                "language": c.language,
                "raw_content": c.content,
            }
            for c in chunks
        ]

        #stores the ids, documents, embeddings, and metadatas
        collection.upsert(
            ids=[c.chunk_id for c in chunks],
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas,
        )
        return len(chunks)

    
    @staticmethod
    def _extract_chunks(results: dict) -> list[CodeChunk]:
        ids = (results.get("ids") or [[]])[0]
        metadatas = (results.get("metadatas") or [[]])[0]
        documents = (results.get("documents") or [[]])[0]

        chunks: list[CodeChunk] = []
        for idx, chunk_id in enumerate(ids):
            meta = metadatas[idx] or {}
            content = str(meta.get("raw_content") or documents[idx])
            chunks.append(
                CodeChunk(
                    chunk_id=str(chunk_id),
                    file_path=str(meta.get("file_path", "")),
                    start_line=int(meta.get("start_line", 1)),
                    end_line=int(meta.get("end_line", 1)),
                    symbol=str(meta["symbol"]) if meta.get("symbol") else None,
                    kind=str(meta.get("kind", "window")),
                    language=str(meta.get("language", "python")),
                    content=content,
                )
            )
        return chunks


    def query_for_issue(
        self,
        collection_name: str,
        issue: Issue,
        top_k: int = 4,
    ) -> list[CodeChunk]:
        """Retrieve same-file chunks first, then top-k cross-file context."""
        safe_name = _sanitize_collection_name(collection_name)
        collection = self._client.get_or_create_collection(name=safe_name)

        count = collection.count()
        if count == 0:
            return []

        query_text = (
            f"File: {issue.file_path} Line: {issue.line} "
            f"Symbol: {issue.symbol or 'unknown'} "
            f"Category: {issue.category.value} Issue: {issue.message}"
        )
        query_embedding = self.embedder.embed([query_text])[0]

        # 1. Prioritize chunks from the flagged file itself.
        same_file_results = collection.query(
            query_embeddings=[query_embedding],
            n_results=min(top_k, count),
            where={"file_path": issue.file_path},
        )
        chunks = self._extract_chunks(same_file_results)
        # Put the chunk covering the exact flagged line first.
        chunks.sort(
            key=lambda c: not (c.start_line <= issue.line <= c.end_line),
        )

        # 2. Fill any remaining slots with cross-file semantic matches.
        if len(chunks) < top_k:
            global_results = collection.query(
                query_embeddings=[query_embedding],
                n_results=min(top_k, count),
            )
            seen_ids = {c.chunk_id for c in chunks}
            for candidate in self._extract_chunks(global_results):
                if candidate.chunk_id not in seen_ids:
                    chunks.append(candidate)
                    seen_ids.add(candidate.chunk_id)
                if len(chunks) >= top_k:
                    break

        return chunks[:top_k]