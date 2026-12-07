from app.services.vector_store import CodeVectorStore, OllamaEmbedder, _sanitize_collection_name


def test_sanitize_collection_name_avoids_collisions() -> None:
    slash_name = _sanitize_collection_name("org/my-repo")
    colon_name = _sanitize_collection_name("org:my-repo")
    long_a = _sanitize_collection_name("a" * 70 + "1")
    long_b = _sanitize_collection_name("a" * 70 + "2")

    assert slash_name != colon_name
    assert long_a != long_b
    for sanitized in (slash_name, colon_name, long_a, long_b):
        assert 3 <= len(sanitized) <= 63
        assert sanitized[0].isalnum() and sanitized[-1].isalnum()