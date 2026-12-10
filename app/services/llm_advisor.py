import difflib
import json
import logging
import re

import httpx

from app.models.schemas import CodeChunk, Issue, RefactorSuggestion

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "You are a senior software engineer performing a focused code review. "
    "Given a static-analysis issue and relevant source code, write a concise 2-3 sentence "
    "explanation of why the issue matters, followed by ONE ```python code block containing "
    "the minimal refactored replacement for the target function or class."
)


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

class OllamaAdvisor:
    """Communicates with LLM"""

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

    def _build_user_prompt(self, issue: Issue, chunks: list[CodeChunk]) -> str:
        context_blocks = "\n\n".join(
           f"### {c.file_path}:{c.start_line}-{c.end_line} "
           f"({c.symbol or c.kind})\n```python\n{c.content}\n```"
           for c in chunks
        )
        return (
            f"Static-analysis finding:\n"
            f"- Tool: {issue.tool} ({issue.rule_id})\n"
            f"- Category / Severity: {issue.category.value} / {issue.severity.value}\n"
            f"- Location: {issue.file_path}:{issue.line}\n"
            f"- Symbol: {issue.symbol or 'N/A'}\n"
            f"- Message: {issue.message}\n\n"
            f"Retrieved code context:\n{context_blocks or '(no chunks retrieved)'}"
        )

    def suggest_refactor(
        self,
        issue: Issue,
        context_chunks: list[CodeChunk],
    ) -> RefactorSuggestion:
        """Ask Ollama for an explanation and refactored code, then compute a diff."""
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
             {"role": "system", "content": _SYSTEM_PROMPT},
             {"role": "user", "content": self._build_user_prompt(issue, context_chunks)},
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
        response.raise_for_status()
        content = str(response.json().get("message", {}).get("content", ""))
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
        )