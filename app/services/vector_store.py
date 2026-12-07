import hashlib
import logging
import re
from pathlib import Path
from typing import Protocol

import chromadb
import httpx

from app.models.schemas import CodeChunk, Issue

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

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Batch-embed texts via Ollama's /api/embed endpoint."""
        if not texts:
            return []

        payload = {"model": self.model, "input": texts}
        if self._client is not None:
            response = self._client.post(f"{self.base_url}/api/embed", json=payload)
        else:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(f"{self.base_url}/api/embed", json=payload)

        response.raise_for_status()
        data = response.json()
        embeddings = data.get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise ValueError("Unexpected response format from Ollama /api/embed")
        return embeddings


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
        if persist_dir is None:
            self._client = chromadb.EphemeralClient()
        else:
            path = Path(persist_dir)
            path.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=str(path))

    def index_chunks(self, collection_name: str, chunks: list[CodeChunk]) -> int:
        """Embed and upsert code chunks into a Chroma collection."""
        if not chunks:
            return 0

        safe_name = _sanitize_collection_name(collection_name)
        collection = self._client.get_or_create_collection(name=safe_name)

        documents = [
            f"# File: {c.file_path} ({c.start_line}-{c.end_line}) [{c.symbol or c.kind}]\n{c.content}"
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

    def query_for_issue(
        self,
        collection_name: str,
        issue: Issue,
        top_k: int = 4,
    ) -> list[CodeChunk]:
        """Retrieve the top-k code chunks most relevant to a static-analysis issue."""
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
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=min(top_k, count),
        )

#ChromaDB returns results in a nested structure because it supports querying multiple input embeddings at once.
        ids = (results.get("ids") or [[]])[0]
        metadatas = (results.get("metadatas") or [[]])[0] #0 extract the first result in the list
        documents = (results.get("documents") or [[]])[0]

#as results are like this:
  #results = {
    #"ids": [["chunk_1", "chunk_2", "chunk_3"]],
    #"metadatas": [ [ {"file_path": "main.py"},{"file_path": "user.py"}, {"file_path": "auth.py"} ] ],
    #"documents": [ [  "def main(): pass","def create_user(): pass","def authenticate(): pass"  ]]
    #}
# tai we need to use idx jate prottek id wise result, metadata and doc rakha jai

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
                    content=content,
                )
            )
        return chunks