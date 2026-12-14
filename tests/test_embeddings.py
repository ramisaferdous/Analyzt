"""Hosted embeddings through an OpenAI-compatible API (e.g. Gemini), selected by settings."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app
from app.services.factory import build_embedder
from app.services.vector_store import OllamaEmbedder, OpenAICompatibleEmbedder

SECRET = "embed-secret-key"


def _embedder(handler, **kwargs) -> OpenAICompatibleEmbedder:  # type: ignore[no-untyped-def]
    return OpenAICompatibleEmbedder(
        base_url="https://llm.example/v1beta/openai/",
        model="gemini-embedding-001",
        api_key=SECRET,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=kwargs.pop("sleep", lambda _s: None),
        **kwargs,
    )


def _reply(texts: list[str], reverse: bool = False) -> httpx.Response:
    data = [
        {"object": "embedding", "index": i, "embedding": [float(len(t))]}
        for i, t in enumerate(texts)
    ]
    if reverse:
        data.reverse()  # providers may return items out of order; "index" is authoritative
    return httpx.Response(200, json={"object": "list", "data": data})


def test_request_shape_and_order() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _reply(json.loads(request.content)["input"], reverse=True)

    vectors = _embedder(handler).embed(["a", "bbb"])

    assert vectors == [[1.0], [3.0]]
    assert str(seen[0].url) == "https://llm.example/v1beta/openai/embeddings"
    assert seen[0].headers["Authorization"] == f"Bearer {SECRET}"
    assert json.loads(seen[0].content) == {"model": "gemini-embedding-001", "input": ["a", "bbb"]}


def test_batches_requests_and_truncates_long_texts() -> None:
    sizes: list[int] = []
    longest: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        texts = json.loads(request.content)["input"]
        sizes.append(len(texts))
        longest.append(max(len(t) for t in texts))
        return _reply(texts)

    vectors = _embedder(handler, batch_size=32).embed(["x" * 5000] + ["y"] * 69)

    assert len(vectors) == 70
    assert sizes == [32, 32, 6]
    assert longest[0] == 4000


def test_rate_limit_is_retried() -> None:
    delays: list[float] = []
    responses = [httpx.Response(429, headers={"Retry-After": "5"})]

    def handler(request: httpx.Request) -> httpx.Response:
        if responses:
            return responses.pop(0)
        return _reply(json.loads(request.content)["input"])

    vectors = _embedder(handler, sleep=delays.append).embed(["a"])

    assert vectors == [[1.0]]
    assert delays == [5.0]


def test_embedding_rate_limit_gives_a_plain_message() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429)

    embedder = _embedder(handler, sleep=lambda _s: None)

    with pytest.raises(httpx.HTTPStatusError) as caught:
        embedder.embed(["a"])

    assert str(caught.value) == (
        "The embeddings provider's rate limit was reached. Wait a minute and try again."
    )


def test_unexpected_response_raises_clear_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": []})

    embedder = _embedder(handler)

    with pytest.raises(ValueError, match="embeddings provider"):
        embedder.embed(["a"])


def test_empty_input_makes_no_request() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    assert _embedder(handler).embed([]) == []


def test_factory_defaults_to_ollama() -> None:
    assert isinstance(build_embedder(Settings()), OllamaEmbedder)


def test_factory_reuses_llm_url_and_key_for_embeddings() -> None:
    cfg = Settings(
        embed_provider="openai_compatible",
        embed_model="gemini-embedding-001",
        llm_base_url="https://shared.example/v1",
        llm_api_key=SECRET,
    )

    embedder = build_embedder(cfg)

    assert isinstance(embedder, OpenAICompatibleEmbedder)
    assert embedder._http.base_url == "https://shared.example/v1"
    assert embedder._http._api_key == SECRET


def test_explicit_embed_settings_win() -> None:
    cfg = Settings(
        embed_provider="openai_compatible",
        embed_model="m",
        embed_base_url="https://embed.example/v1",
        embed_api_key="embed-only",
        llm_base_url="https://shared.example/v1",
        llm_api_key=SECRET,
    )

    embedder = build_embedder(cfg)

    assert embedder._http.base_url == "https://embed.example/v1"  # type: ignore[attr-defined]
    assert embedder._http._api_key == "embed-only"  # type: ignore[attr-defined]


def test_hosted_embeddings_require_model_and_url() -> None:
    cfg = Settings(embed_provider="openai_compatible")

    with pytest.raises(RuntimeError, match="EMBED_MODEL"):
        cfg.validate_runtime()


def test_health_reports_embed_provider_without_key() -> None:
    cfg = Settings(
        embed_provider="openai_compatible",
        embed_model="gemini-embedding-001",
        llm_base_url="https://shared.example/v1",
        embed_api_key=SECRET,
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: cfg

    resp = TestClient(app).get("/health")

    assert resp.json()["embed_provider"] == "openai_compatible"
    assert resp.json()["embed_model"] == "gemini-embedding-001"
    assert SECRET not in resp.text
