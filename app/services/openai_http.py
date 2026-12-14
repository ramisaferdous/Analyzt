"""HTTP calls to OpenAI-style APIs, shared by the hosted chat advisor and the hosted embedder."""

import logging
import time
from collections.abc import Callable

import httpx

logger = logging.getLogger(__name__)


class OpenAIStyleClient:
    """POSTs JSON to an OpenAI-style API (OpenAI, Gemini's compatible endpoint, Groq, ...).

    Rate limits (429) and overload (503) are retried: honouring Retry-After when the provider
    sends it (capped), otherwise backing off exponentially. Other errors raise immediately.
    """

    RETRY_STATUS_CODES = frozenset({429, 503})
    MAX_RETRY_DELAY_SECONDS = 30.0

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        timeout_seconds: int = 60,
        max_retries: int = 3,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        label: str = "LLM provider",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._api_key = api_key
        self._client = client
        self._sleep = sleep
        self._label = label

    def post_json(self, path: str, payload: dict) -> object:
        """POST payload to base_url/path and return the decoded JSON response."""
        url = f"{self.base_url}/{path.lstrip('/')}"
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}

        attempt = 0
        while True:
            response = self._post(url, payload, headers)
            if response.status_code in self.RETRY_STATUS_CODES and attempt < self.max_retries:
                delay = self._retry_delay(response, attempt)
                logger.warning(
                    "%s returned %s; retrying in %.1fs (%d/%d)",
                    self._label,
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
            logger.error("%s error %s: %s", self._label, response.status_code, response.text[:500])
        response.raise_for_status()
        return response.json()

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
