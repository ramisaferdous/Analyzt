import time

import pytest

from app.services.llm_advisor import _parse_llm_json


def test_parses_json_inside_a_fence() -> None:
    reply = '```json\n{"explanation": " Why. ", "refactored_code": "x = 1"}\n```'

    assert _parse_llm_json(reply) == {"explanation": "Why.", "refactored_code": "x = 1"}


def test_parses_plain_json() -> None:
    reply = '{"explanation": "Why.", "refactored_code": "pass"}'

    assert _parse_llm_json(reply) == {"explanation": "Why.", "refactored_code": "pass"}


@pytest.mark.parametrize("fence", ["```python", "```"])
def test_parses_markdown_reply_with_code_fence(fence: str) -> None:
    reply = f"Split the function.\n\n{fence}\ndef f():\n    return 1\n```\n"

    parsed = _parse_llm_json(reply)

    assert parsed["explanation"] == "Split the function."
    assert parsed["refactored_code"] == "def f():\n    return 1"


def test_reply_without_code_is_returned_as_explanation() -> None:
    assert _parse_llm_json("  Nothing to change.  ") == {
        "explanation": "Nothing to change.",
        "refactored_code": "",
    }


@pytest.mark.parametrize("opening", ["```json", "```python", "```"])
def test_unclosed_fence_followed_by_whitespace_is_parsed_in_linear_time(opening: str) -> None:
    # A degenerating model can emit an unclosed fence, a long run of whitespace and then more
    # text. The previous patterns took seconds (then minutes) on input like this; it must be
    # instant. (The trailing "x" matters: _parse_llm_json strips trailing whitespace first.)
    reply = opening + " " * 50_000 + "x"

    started = time.perf_counter()
    parsed = _parse_llm_json(reply)
    elapsed = time.perf_counter() - started

    assert elapsed < 1.0
    assert parsed["refactored_code"] == ""
