"""The seam between the router and Groq.

One coroutine, returning the response body and its headers. Narrow on purpose:
the router needs the rate-limit headers, which the SDK exposes only through
`with_raw_response`, and a narrow seam means the test double cannot drift into
emulating SDK behaviour the router never uses.

SDK retries are disabled. The router owns failover policy, and a silent retry
inside the SDK would hide the 429 that the bucket logic needs to see.
"""

import inspect
import json
from dataclasses import dataclass
from typing import Any, Protocol

from agentflow.config import get_settings


@dataclass(frozen=True)
class TransportResponse:
    body: dict
    headers: dict


class TransportError(Exception):
    """Any non-retryable upstream failure: 4xx, 5xx, connection, timeout."""


class RateLimited(TransportError):
    """429. Carries the server's `retry-after` when it supplied one."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class Transport(Protocol):
    async def create(self, model: str, body: dict) -> TransportResponse: ...


async def body_of(raw: Any) -> dict:
    """Extract the JSON body from a Groq raw response.

    `AsyncAPIResponse.text` is an async *method*, not a property, so reading it
    as an attribute yields a bound method and `json.loads` fails on it. The
    underlying httpx response carries a plain string, so that is preferred,
    with `parse()` as the fallback.

    This cannot be caught by a transport-level fake — the fake replaces this
    code rather than exercising it — which is why `scripts/live_contract_check`
    exists and why it is the thing that found it.
    """
    http_response = getattr(raw, "http_response", None)
    if http_response is not None and isinstance(
        getattr(http_response, "text", None), str
    ):
        return json.loads(http_response.text)

    text = getattr(raw, "text", None)
    if callable(text):
        value = text()
        if inspect.isawaitable(value):
            value = await value
        return json.loads(value)
    if isinstance(text, str):
        return json.loads(text)

    parsed = raw.parse()
    if inspect.isawaitable(parsed):
        parsed = await parsed
    return parsed.model_dump()


def _retry_after_of(exc: Any) -> float | None:
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if not headers:
        return None
    try:
        return float(headers.get("retry-after"))
    except (TypeError, ValueError):
        return None


class GroqTransport:
    """Real transport over the official Groq async SDK."""

    def __init__(self, api_key: str | None = None) -> None:
        self._api_key = api_key or get_settings().groq_api_key
        self._client: Any = None

    def _client_or_create(self) -> Any:
        if self._client is None:
            from groq import AsyncGroq

            self._client = AsyncGroq(api_key=self._api_key, max_retries=0)
        return self._client

    async def create(self, model: str, body: dict) -> TransportResponse:
        from groq import APIConnectionError, APIStatusError, APITimeoutError
        from groq import RateLimitError

        client = self._client_or_create()
        try:
            raw = await client.chat.completions.with_raw_response.create(
                model=model, **body
            )
        except RateLimitError as exc:
            raise RateLimited(str(exc), retry_after=_retry_after_of(exc)) from exc
        except (APIStatusError, APIConnectionError, APITimeoutError) as exc:
            raise TransportError(str(exc)) from exc

        return TransportResponse(
            body=await body_of(raw), headers=dict(raw.headers)
        )

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None
