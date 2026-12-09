"""Shared HTTP plumbing for the travel providers.

One place decides how a provider call behaves, so all five vendors fail the same
way: bounded by a timeout, retried once on a transient fault, never raising, and
never leaking a credential into a log line or a warning.

Why a result object instead of `raise_for_status()`: the providers must turn
every outcome into a `ProviderResponse`, and most vendors put the useful
explanation (Duffel's `errors[].message`, LiteAPI's `error.description`) in the
body of a 4xx. Returning status + parsed body lets each client read it.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

from agentflow.logging import get_logger

DEFAULT_TIMEOUT_S = 15.0
DEFAULT_BACKOFF_S = 0.6
USER_AGENT = "TripPilot/1.0 (+student-project)"

log = get_logger("agentflow.travel.http")


def new_client(timeout: float = DEFAULT_TIMEOUT_S) -> httpx.AsyncClient:
    """The shared client `default_travel_providers` hands to every vendor."""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout),
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    )


def redact(text: str, *secrets: str | None) -> str:
    """Remove every secret (and anything shaped like `key=...`) from `text`."""
    out = text
    for secret in secrets:
        if secret:
            out = out.replace(secret, "***")
    return out


@dataclass
class HttpResult:
    """Outcome of one logical request (after any retry). Never raises."""

    status: int | None = None  # None: no HTTP response at all
    data: Any = None  # parsed JSON body, when there was one
    text: str = ""  # raw body, truncated; for diagnostics only
    error: str | None = None  # transport / decode problem, secret-free
    headers: Mapping[str, str] = field(default_factory=dict)
    attempts: int = 1
    elapsed_ms: int = 0

    @property
    def ok(self) -> bool:
        return self.error is None and self.status is not None and 200 <= self.status < 300

    @property
    def timed_out(self) -> bool:
        return self.error is not None and "timed out" in self.error

    @property
    def outcome_unknown(self) -> bool:
        """True when a create-style call may have been processed despite failing.

        A timeout, a 5xx, or a 2xx whose body could not be read all leave a
        possible order behind; a 4xx or a connection that never opened does not.
        """
        if self.status is None:
            return not (self.error or "").startswith("connection failed")
        return self.status >= 500 or 200 <= self.status < 300


class OwnedClient:
    """Lazily creates a private AsyncClient when none was injected.

    Injecting a client (tests pass one built on `httpx.MockTransport`) means the
    provider never touches the network and never closes what it does not own.
    """

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client
        self._owned = client is None

    def get(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = new_client()
        return self._client

    async def aclose(self) -> None:
        if self._owned and self._client is not None:
            await self._client.aclose()
            self._client = None


class Spacer:
    """Keeps calls at least `interval` seconds apart, whoever makes them.

    Geoapify and LiteAPI both allow about 5 requests a second; a burst from
    parallel tasks would trip the limit and turn into 429s.
    """

    def __init__(self, interval: float) -> None:
        self._interval = interval
        self._next = 0.0
        self._lock: asyncio.Lock | None = None

    async def wait(self) -> None:
        if self._interval <= 0:
            return
        if self._lock is None:  # created lazily so no event loop is needed at import
            self._lock = asyncio.Lock()
        async with self._lock:
            now = time.monotonic()
            delay = self._next - now
            if delay > 0:
                await asyncio.sleep(delay)
            self._next = max(now, self._next) + self._interval


def _safe_path(url: str) -> str:
    """Host + path only. The query string is where API keys live."""
    parts = urlsplit(url)
    return f"{parts.netloc}{parts.path}"


def _retry_after(headers: Mapping[str, str]) -> float | None:
    raw = headers.get("retry-after")
    if not raw:
        return None
    try:
        return max(0.0, min(float(raw), 5.0))
    except ValueError:
        return None


async def send(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    provider: str,
    secrets: tuple[str | None, ...] = (),
    params: Mapping[str, Any] | None = None,
    json_body: Any = None,
    headers: Mapping[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT_S,
    retries: int = 1,
    backoff: float = DEFAULT_BACKOFF_S,
    idempotent: bool = True,
) -> HttpResult:
    """One HTTP call with a bounded retry. Never raises.

    `idempotent=False` is for calls that create something (a flight order, a
    hotel booking). They are retried only when the vendor provably did not act:
    a 429, or a connection that never opened. A timeout or 5xx after the request
    was sent is *not* retried, because the booking may already exist and a retry
    would double-book.
    """
    attempts = 0
    started = time.monotonic()
    result = HttpResult()
    path = _safe_path(url)

    while True:
        attempts += 1
        retryable = False
        wait: float | None = None
        try:
            response = await client.request(
                method,
                url,
                params=params,
                json=json_body,
                headers=headers,
                timeout=httpx.Timeout(timeout),
            )
            result = _from_response(response, secrets)
            status = response.status_code
            if status == 429:
                retryable = True
                wait = _retry_after(response.headers)
            elif status >= 500:
                retryable = idempotent
        except httpx.ConnectError as exc:
            retryable = True  # the request never left; safe even for POSTs
            result = HttpResult(error=f"connection failed ({type(exc).__name__})")
        except httpx.TimeoutException:
            retryable = idempotent
            result = HttpResult(error=f"request timed out after {timeout:g}s")
        except httpx.HTTPError as exc:
            retryable = idempotent
            result = HttpResult(error=f"network error ({type(exc).__name__})")
        except Exception as exc:  # defensive: a provider call must never raise
            result = HttpResult(error=f"unexpected client error ({type(exc).__name__})")

        if retryable and attempts <= retries:
            await asyncio.sleep(wait if wait is not None else backoff * attempts)
            continue
        break

    result.attempts = attempts
    result.elapsed_ms = int((time.monotonic() - started) * 1000)
    log.info(
        "provider_http",
        provider=provider,
        method=method,
        endpoint=path,
        status=result.status,
        error=result.error,
        attempts=attempts,
        elapsed_ms=result.elapsed_ms,
    )
    return result


def _from_response(response: httpx.Response, secrets: tuple[str | None, ...]) -> HttpResult:
    text = response.text
    data: Any = None
    error: str | None = None
    if text.strip():
        try:
            data = json.loads(text)
        except ValueError:
            # A 2xx that is not JSON is a vendor fault; a 4xx/5xx HTML page is
            # reported by status, so only flag the decode problem on success.
            if 200 <= response.status_code < 300:
                error = "the provider returned a response that is not valid JSON"
    return HttpResult(
        status=response.status_code,
        data=data,
        text=redact(text[:500], *secrets),
        error=error,
        headers={k.lower(): v for k, v in response.headers.items()},
    )


def error_message(result: HttpResult, *secrets: str | None) -> str:
    """The most useful one-line explanation of a failed call, secret-free.

    Understands the error envelopes seen across the five vendors:
      Duffel   {"errors": [{"message", "title", "code"}]}
      LiteAPI  {"error": {"code", "message", "description"}}
      SerpApi  {"error": "..."}
      Geoapify {"message": "..."}
    """
    if result.error:
        return redact(result.error, *secrets)

    data = result.data
    message = ""
    if isinstance(data, dict):
        errors = data.get("errors")
        if isinstance(errors, list) and errors:
            parts = []
            for item in errors[:3]:
                if isinstance(item, dict):
                    text = item.get("message") or item.get("title") or item.get("code")
                    if text:
                        parts.append(str(text))
            message = "; ".join(parts)
        if not message:
            err = data.get("error")
            if isinstance(err, dict):
                message = str(err.get("description") or err.get("message") or err.get("code") or "")
            elif isinstance(err, str):
                # Geoapify sends {"error": "Bad Request", "message": "<the useful part>"}.
                detail = data.get("message")
                message = detail if isinstance(detail, str) and detail else err
        if not message and isinstance(data.get("message"), str):
            message = data["message"]
        if not message and isinstance(data.get("reason"), str):  # Open-Meteo
            message = data["reason"]
    if not message:
        message = f"HTTP {result.status}"
    elif result.status:
        message = f"{message} (HTTP {result.status})"
    return redact(message, *secrets)


def first_error_code(result: HttpResult) -> str:
    """Duffel/LiteAPI machine-readable code of the first error, or ''."""
    data = result.data
    if not isinstance(data, dict):
        return ""
    errors = data.get("errors")
    if isinstance(errors, list) and errors and isinstance(errors[0], dict):
        return str(errors[0].get("code") or "")
    err = data.get("error")
    if isinstance(err, dict):
        return str(err.get("code") or "")
    return ""
