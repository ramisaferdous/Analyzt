import difflib
import json
import logging
import re
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from typing import Protocol

import httpx

from app.models.schemas import CodeChunk, Issue, RefactorSuggestion

logger = logging.getLogger(__name__)


def _system_prompt(language: str, multiple: bool = False) -> str:
    prompt = (
        "You are a senior software engineer performing a focused code review. "
        "Given a static-analysis issue and relevant source code, write a concise 2-3 sentence "
        f"explanation of why the issue matters, followed by ONE ```{language} code block "
        "containing the minimal refactored replacement for the target function or class."
    )
    if multiple:
        prompt += " Several findings are listed; address all of them in that single refactor."
    return prompt


def build_unified_diff(original: str, refactored: str, file_path: str) -> str:
    """Compute a unified diff between original and refactored code snippets."""
    original_lines = original.splitlines(keepends=True)
    refactored_lines = refactored.splitlines(keepends=True)
    diff = difflib.unified_diff(
        original_lines,
        refactored_lines,
        fromfile=f"a/{file_path}",
        tofile=f"b/{file_path}",
    )
    return "".join(diff)


def _select_primary_chunk(issue: Issue, chunks: list[CodeChunk]) -> CodeChunk | None:
    """Pick the chunk in the same file most likely containing the flagged line."""
    same_file = [c for c in chunks if c.file_path == issue.file_path]
    for chunk in same_file:
        if chunk.start_line <= issue.line <= chunk.end_line:
            return chunk
    return same_file[0] if same_file else None


def _parse_llm_json(raw_text: str) -> dict[str, str]:
    """Extract explanation and refactored code from either JSON or Markdown output."""
    cleaned = raw_text.strip()

    json_match = re.search(r"```json\s*(.*?)\s*```", cleaned, flags=re.DOTALL)
    json_candidate = json_match.group(1).strip() if json_match else cleaned
    try:
        parsed = json.loads(json_candidate)
        if isinstance(parsed, dict):
            return {
                "explanation": str(parsed.get("explanation", "")).strip(),
                "refactored_code": str(parsed.get("refactored_code", "")).strip(),
            }
    except json.JSONDecodeError:
        pass

    code_match = re.search(r"```(?:python)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL)
    if code_match:
        code = code_match.group(1).strip()
        explanation = (cleaned[: code_match.start()] + cleaned[code_match.end() :]).strip()
        return {"explanation": explanation, "refactored_code": code}

    return {"explanation": cleaned, "refactored_code": ""}


class LLMAdvisor(Protocol):
    """Anything that can turn a static-analysis issue plus context into a suggestion."""

    def suggest_refactor(
        self,
        issue: Issue,
        context_chunks: list[CodeChunk],
        related_issues: Sequence[Issue] = (),
    ) -> RefactorSuggestion: ...


class BaseAdvisor(ABC):
    """Shared prompt building, parsing and diffing; providers only implement _complete."""

    @abstractmethod
    def _complete(self, system_prompt: str, user_prompt: str) -> str:
        """Send the prompts to the model and return its raw text reply."""

    def _build_user_prompt(
        self,
        issue: Issue,
        chunks: list[CodeChunk],
        related_issues: Sequence[Issue] = (),
    ) -> str:
        context_blocks = "\n\n".join(
            f"### {c.file_path}:{c.start_line}-{c.end_line} "
            f"({c.symbol or c.kind})\n```{c.language}\n{c.content}\n```"
            for c in chunks
        )
        related_block = ""
        if related_issues:
            lines = "\n".join(
                f"- {r.tool} ({r.rule_id}) at {r.file_path}:{r.line}: {r.message}"
                for r in related_issues
            )
            related_block = f"Related findings in the same code (fix these too):\n{lines}\n\n"
        return (
            f"Static-analysis finding:\n"
            f"- Tool: {issue.tool} ({issue.rule_id})\n"
            f"- Category / Severity: {issue.category.value} / {issue.severity.value}\n"
            f"- Location: {issue.file_path}:{issue.line}\n"
            f"- Symbol: {issue.symbol or 'N/A'}\n"
            f"- Message: {issue.message}\n\n"
            f"{related_block}"
            f"Retrieved code context:\n{context_blocks or '(no chunks retrieved)'}"
        )

    def suggest_refactor(
        self,
        issue: Issue,
        context_chunks: list[CodeChunk],
        related_issues: Sequence[Issue] = (),
    ) -> RefactorSuggestion:
        """Ask the model for an explanation and refactored code, then compute a diff."""
        content = self._complete(
            _system_prompt(issue.language, multiple=bool(related_issues)),
            self._build_user_prompt(issue, context_chunks, related_issues),
        )
        parsed = _parse_llm_json(content)

        primary = _select_primary_chunk(issue, context_chunks)
        original_code = primary.content if primary else ""
        suggested_code = parsed["refactored_code"]
        diff = (
            build_unified_diff(original_code, suggested_code, issue.file_path)
            if original_code and suggested_code
            else ""
        )

        return RefactorSuggestion(
            issue=issue,
            explanation=parsed["explanation"] or "No explanation returned by model.",
            suggested_code=suggested_code,
            unified_diff=diff,
            context_chunk_ids=[c.chunk_id for c in context_chunks],
            related_issues=list(related_issues),
        )


class OllamaAdvisor(BaseAdvisor):
    """Local LLM served by Ollama (free, private, slow on CPU)."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "llama3.2",
        timeout_seconds: int = 120,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._client = client

    def _complete(self, system_prompt: str, user_prompt: str) -> str:
        payload = {
            "model": self.model,
            "stream": False,
            "options": {
                "num_ctx": 2048,
                "num_predict": 400,
                "repeat_penalty": 1.15,
                "temperature": 0.2,
            },
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        if self._client is not None:
            response = self._client.post(f"{self.base_url}/api/chat", json=payload)
        else:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(f"{self.base_url}/api/chat", json=payload)
        if response.is_error:
            logger.error("Ollama /api/chat error %s: %s", response.status_code, response.text)
        response.raise_for_status()
        return str(response.json().get("message", {}).get("content", ""))


class OpenAICompatibleAdvisor(BaseAdvisor):
    """Any hosted or self-hosted server that speaks the OpenAI chat-completions format.

    Works with OpenAI, Google Gemini's OpenAI-compatible endpoint, Groq, OpenRouter, vLLM, etc.
    """

    RETRY_STATUS_CODES = frozenset({429, 503})
    MAX_RETRY_DELAY_SECONDS = 30.0

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout_seconds: int = 60,
        max_retries: int = 3,
        max_tokens: int = 800,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.max_tokens = max_tokens
        self._api_key = api_key
        self._client = client
        self._sleep = sleep

    def _complete(self, system_prompt: str, user_prompt: str) -> str:
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "max_tokens": self.max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        url = f"{self.base_url}/chat/completions"

        attempt = 0
        while True:
            response = self._post(url, payload, headers)
            if response.status_code in self.RETRY_STATUS_CODES and attempt < self.max_retries:
                delay = self._retry_delay(response, attempt)
                logger.warning(
                    "LLM provider returned %s; retrying in %.1fs (%d/%d)",
                    response.status_code,
                    delay,
                    attempt + 1,
                    self.max_retries,
                )
                self._sleep(delay)
                attempt += 1
                continue
            break

        if response.is_error:
            logger.error("LLM chat error %s: %s", response.status_code, response.text[:500])
        response.raise_for_status()
        return self._extract_content(response.json())

    def _post(self, url: str, payload: dict, headers: dict[str, str]) -> httpx.Response:
        if self._client is not None:
            return self._client.post(url, json=payload, headers=headers)
        with httpx.Client(timeout=self.timeout_seconds) as client:
            return client.post(url, json=payload, headers=headers)

    def _retry_delay(self, response: httpx.Response, attempt: int) -> float:
        header = response.headers.get("Retry-After", "")
        try:
            delay = float(header)
        except ValueError:
            delay = float(2**attempt)
        return max(0.0, min(delay, self.MAX_RETRY_DELAY_SECONDS))

    @staticmethod
    def _extract_content(data: object) -> str:
        try:
            content = data["choices"][0]["message"]["content"]  # type: ignore[index]
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError("Unexpected response format from the LLM provider.") from exc
        return str(content or "")
