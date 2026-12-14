import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app
from app.models.schemas import CodeChunk, Issue, IssueCategory, IssueSeverity
from app.services.factory import build_advisor
from app.services.llm_advisor import OllamaAdvisor, OpenAICompatibleAdvisor
from app.services.openai_http import ProviderRateLimitError, _requested_wait

SECRET = "sk-super-secret-key"
REPLY = json.dumps({"explanation": "Split it up.", "refactored_code": "def f():\n    return 2\n"})


def _issue() -> Issue:
    return Issue(
        tool="radon",
        rule_id="CC-C",
        category=IssueCategory.COMPLEXITY,
        severity=IssueSeverity.HIGH,
        file_path="demo.py",
        line=1,
        message="too complex",
    )


def _chunk() -> CodeChunk:
    return CodeChunk(
        chunk_id="demo.py:1-2",
        file_path="demo.py",
        start_line=1,
        end_line=2,
        symbol="f",
        kind="function",
        content="def f():\n    return 1\n",
    )


def _advisor(handler, **kwargs) -> OpenAICompatibleAdvisor:  # type: ignore[no-untyped-def]
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAICompatibleAdvisor(
        base_url="https://llm.example/v1/",
        model="fast-model",
        api_key=SECRET,
        client=client,
        sleep=kwargs.pop("sleep", lambda _s: None),
        **kwargs,
    )


def _ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": REPLY}}]})


def test_openai_compatible_request_shape_and_parsing() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _ok(request)

    suggestion = _advisor(handler).suggest_refactor(_issue(), [_chunk()])

    request = seen[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://llm.example/v1/chat/completions"
    assert request.headers["Authorization"] == f"Bearer {SECRET}"
    assert body["model"] == "fast-model"
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert "```python" in body["messages"][0]["content"]
    assert suggestion.explanation == "Split it up."
    assert "return 2" in suggestion.suggested_code
    assert "-    return 1" in suggestion.unified_diff  # diff against the retrieved chunk


def test_no_authorization_header_without_api_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _ok(request)

    advisor = OpenAICompatibleAdvisor(
        base_url="http://localhost:8000/v1",
        model="local",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    advisor.suggest_refactor(_issue(), [_chunk()])

    assert "Authorization" not in seen[0].headers


def test_rate_limit_is_retried_honouring_retry_after() -> None:
    responses = [
        httpx.Response(429, headers={"Retry-After": "7"}),
        httpx.Response(429),
        httpx.Response(200, json={"choices": [{"message": {"content": REPLY}}]}),
    ]
    delays: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    suggestion = _advisor(handler, sleep=delays.append).suggest_refactor(_issue(), [_chunk()])

    assert suggestion.explanation == "Split it up."
    assert delays == [7.0, 20.0]  # Retry-After first, then 429 backoff (10 s * 2**1)


def test_backoff_without_hint_is_capped() -> None:
    responses = [httpx.Response(429) for _ in range(4)]
    responses.append(httpx.Response(200, json={"choices": [{"message": {"content": REPLY}}]}))
    delays: list[float] = []

    _advisor(lambda r: responses.pop(0), sleep=delays.append, max_retries=4).suggest_refactor(
        _issue(), [_chunk()]
    )

    assert delays == [10.0, 20.0, 40.0, 60.0]


RETRY_INFO = "type.googleapis.com/google.rpc.RetryInfo"


def _gemini_429(retry_delay: str, message: str) -> httpx.Response:
    # Gemini's real shape: a list holding one error, the wait in RetryInfo, no Retry-After header.
    return httpx.Response(
        429,
        json=[
            {
                "error": {
                    "code": 429,
                    "message": message,
                    "status": "RESOURCE_EXHAUSTED",
                    "details": [
                        {"@type": RETRY_INFO, "retryDelay": retry_delay}
                    ],
                }
            }
        ],
    )


def test_gemini_retry_delay_in_body_is_honoured() -> None:
    responses = [
        _gemini_429("34s", "Quota exceeded for metric: ...per_minute. Please retry in 34.2s."),
        httpx.Response(200, json={"choices": [{"message": {"content": REPLY}}]}),
    ]
    delays: list[float] = []

    _advisor(lambda r: responses.pop(0), sleep=delays.append).suggest_refactor(
        _issue(), [_chunk()]
    )

    assert delays == [34.0]


def test_daily_quota_fails_at_once_with_a_plain_message() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return _gemini_429("42112s", "Quota exceeded ... per day. Please retry in 11h41m52.6s.")

    delays: list[float] = []
    advisor = _advisor(handler, sleep=delays.append)

    with pytest.raises(ProviderRateLimitError, match="quota is used up .* about 12 h"):
        advisor.suggest_refactor(_issue(), [_chunk()])

    assert calls["n"] == 1  # no retries: waiting hours inside a job helps no one
    assert delays == []


def test_wait_is_read_from_the_message_when_details_are_missing() -> None:
    response = httpx.Response(
        429, json={"error": {"message": "Please retry in 1m30s.", "status": "RESOURCE_EXHAUSTED"}}
    )
    assert _requested_wait(response) == 90.0


def test_gives_up_after_max_retries() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(429)

    advisor = _advisor(handler, max_retries=2)

    issue, chunk = _issue(), _chunk()

    with pytest.raises(ProviderRateLimitError, match="rate limit was reached. Wait a minute"):
        advisor.suggest_refactor(issue, [chunk])

    assert calls["n"] == 3  # first try + 2 retries


def test_client_errors_are_not_retried() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(401, json={"error": "bad key"})

    advisor = _advisor(handler)

    issue, chunk = _issue(), _chunk()

    with pytest.raises(httpx.HTTPStatusError):
        advisor.suggest_refactor(issue, [chunk])

    assert calls["n"] == 1


def test_unexpected_response_shape_raises_clear_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"oops": True})

    advisor = _advisor(handler)

    issue, chunk = _issue(), _chunk()

    with pytest.raises(ValueError, match="Unexpected response"):
        advisor.suggest_refactor(issue, [chunk])


def test_factory_selects_provider() -> None:
    assert isinstance(build_advisor(Settings()), OllamaAdvisor)

    hosted = Settings(
        llm_provider="openai_compatible",
        llm_base_url="https://llm.example/v1",
        llm_model="fast-model",
        llm_api_key=SECRET,
    )
    assert isinstance(build_advisor(hosted), OpenAICompatibleAdvisor)


def test_hosted_provider_requires_url_and_model() -> None:
    settings = Settings(llm_provider="openai_compatible")

    with pytest.raises(RuntimeError, match="LLM_BASE_URL"):
        settings.validate_runtime()


def test_api_key_never_exposed() -> None:
    cfg = Settings(
        llm_provider="openai_compatible",
        llm_base_url="https://llm.example/v1",
        llm_model="fast-model",
        llm_api_key=SECRET,
    )
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: cfg

    health = TestClient(app).get("/health")

    assert health.json()["llm_provider"] == "openai_compatible"
    assert health.json()["llm_model"] == "fast-model"
    for text in (health.text, repr(cfg), str(cfg.model_dump())):
        assert SECRET not in text


def test_token_budget_and_reasoning_effort_are_sent() -> None:
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return _ok(request)

    _advisor(handler, max_tokens=4096, reasoning_effort="low").suggest_refactor(
        _issue(), [_chunk()]
    )
    _advisor(handler).suggest_refactor(_issue(), [_chunk()])

    assert seen[0]["max_tokens"] == 4096
    assert seen[0]["reasoning_effort"] == "low"
    assert "reasoning_effort" not in seen[1]  # left to the provider's default when unset


def test_reply_cut_off_before_answering_explains_the_fix() -> None:
    # What Gemini returns when hidden thinking uses the whole max_tokens budget.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"finish_reason": "length", "message": {"role": "assistant"}}]},
        )

    with pytest.raises(ValueError, match="LLM_MAX_TOKENS"):
        _advisor(handler).suggest_refactor(_issue(), [_chunk()])


def test_factory_passes_token_settings() -> None:
    cfg = Settings(
        llm_provider="openai_compatible",
        llm_base_url="https://llm.example/v1",
        llm_model="fast-model",
        llm_max_tokens=3000,
        llm_reasoning_effort="low",
    )
    advisor = build_advisor(cfg)

    assert isinstance(advisor, OpenAICompatibleAdvisor)
    assert advisor.max_tokens == 3000
    assert advisor.reasoning_effort == "low"
    unset = build_advisor(cfg.model_copy(update={"llm_reasoning_effort": ""}))
    assert isinstance(unset, OpenAICompatibleAdvisor)
    assert unset.reasoning_effort is None
