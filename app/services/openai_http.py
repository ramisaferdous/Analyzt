"""HTTP calls to OpenAI-style APIs, shared by the hosted chat advisor and the hosted embedder."""

import logging
import re
import time
from collections.abc import Callable

import httpx

logger = logging.getLogger(__name__)

# Gemini's quota errors carry the wait in the body, not in a Retry-After header: as a
# google.rpc.RetryInfo "retryDelay" ("34s") and in the message ("Please retry in 11h41m52.6s").
_RETRY_IN_MESSAGE = re.compile(r"retry in (?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?", re.IGNORECASE)


class ProviderRateLimitError(httpx.HTTPStatusError):
    """The provider kept refusing with 429. str() is a plain message suitable for end users."""


class OpenAIStyleClient:
    """POSTs JSON to an OpenAI-style API (OpenAI, Gemini's compatible endpoint, Groq, ...).

    Rate limits (429) and overload (503) are retried, waiting as long as the provider asks
    (Retry-After, or Gemini's retryDelay in the body). Without a hint, 429s back off from 10 s so
    a per-minute quota can reset, and 503s from 2 s. A wait longer than MAX_RETRY_DELAY_SECONDS
    means a daily quota is used up: that fails at once instead of holding the job. Other errors
    raise immediately.
    """

    RETRY_STATUS_CODES = frozenset({429, 503})
    MAX_RETRY_DELAY_SECONDS = 60.0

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
                if delay is None:
                    break  # the provider asks for a wait far beyond a retry: don't hold the job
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
        if response.status_code == 429:
            raise ProviderRateLimitError(
                self._rate_limit_message(response), request=response.request, response=response
            )
        response.raise_for_status()
        return response.json()

    def _post(self, url: str, payload: dict, headers: dict[str, str]) -> httpx.Response:
        if self._client is not None:
            return self._client.post(url, json=payload, headers=headers)
        with httpx.Client(timeout=self.timeout_seconds) as client:
            return client.post(url, json=payload, headers=headers)

    def _retry_delay(self, response: httpx.Response, attempt: int) -> float | None:
        """Seconds to wait before retrying, or None when the provider asks for too long a wait."""
        hint = _requested_wait(response)
        if hint is not None:
            return None if hint > self.MAX_RETRY_DELAY_SECONDS else max(0.0, hint)
        base = 10.0 if response.status_code == 429 else 2.0
        return min(base * 2**attempt, self.MAX_RETRY_DELAY_SECONDS)

    def _rate_limit_message(self, response: httpx.Response) -> str:
        who = self._label[:1].lower() + self._label[1:]
        wait = _requested_wait(response)
        if wait is not None and wait > self.MAX_RETRY_DELAY_SECONDS:
            return (
                f"The {who}'s quota is used up for now (it asks to wait about {_human(wait)}). "
                "Try again later, or switch to a model or API key with a higher limit."
            )
        return f"The {who}'s rate limit was reached. Wait a minute and try again."


def _requested_wait(response: httpx.Response) -> float | None:
    """The wait the provider asks for, in seconds, from Retry-After or the error body."""
    try:
        return float(response.headers.get("Retry-After", ""))
    except ValueError:
        pass
    try:
        body = response.json()
    except ValueError:
        return None
    if isinstance(body, list) and body:
        body = body[0]
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return None
    for detail in error.get("details") or []:
        delay = detail.get("retryDelay") if isinstance(detail, dict) else None
        if isinstance(delay, str) and delay.endswith("s"):
            try:
                return float(delay[:-1])
            except ValueError:
                pass
    match = _RETRY_IN_MESSAGE.search(str(error.get("message", "")))
    if match and any(match.groups()):
        hours, minutes, seconds = (float(g or 0) for g in match.groups())
        return hours * 3600 + minutes * 60 + seconds
    return None


def _human(seconds: float) -> str:
    if seconds >= 3600:
        return f"{round(seconds / 3600)} h"
    if seconds >= 60:
        return f"{round(seconds / 60)} min"
    return f"{round(seconds)} s"
