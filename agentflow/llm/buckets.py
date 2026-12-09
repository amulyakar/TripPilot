"""Per-model rate-limit accounting, seeded from live response headers.

Groq's limits are per model, not per account: measured 2026-11-12, draining
gpt-oss-120b to 7,468 remaining tokens left gpt-oss-20b at 7,917 and
qwen3.8-27b at 7,976. So the real ceiling is roughly 24,000 TPM across the
three text models rather than 8,000, and routing around a depleted model is
worth doing.

Headroom is read from `x-ratelimit-remaining-*` rather than estimated, because
a measured number survives assumptions about what else has been spending it.

**A reading expires.** This is not a detail — without it the router has a
self-trapping bug. A reading only refreshes on a *successful* response, so once
a model reads low, `can_afford` refuses it, which means no call is made, which
means no new header arrives, which means it reads low forever. A model that was
busy for one second would be excluded permanently, and after a few workflows
every model looks exhausted and runs start failing with "every model in the
chain failed". Groq's own `x-ratelimit-reset-*` header says the window is about
four seconds, so a reading older than that is discarded and one probe call is
allowed through to re-measure.
"""

import re
import time

#: Used when the server did not tell us when the window resets. Comfortably
#: past the observed ~4s token window, short enough to recover within a run.
DEFAULT_TTL_SECONDS = 10.0

#: Never trust a reading for longer than this, whatever the header claims.
MAX_TTL_SECONDS = 60.0

_DURATION = re.compile(r"(?:(\d+(?:\.\d+)?)m)?(?:(\d+(?:\.\d+)?)s)?")


def _now() -> float:
    """Indirected so tests can move the clock."""
    return time.monotonic()


def _parse_int(raw: str | None) -> int | None:
    if raw is None:
        return None
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return None


def _parse_duration(raw: str | None) -> float | None:
    """Parse Groq's reset format: '4s', '3.99s', '1m26.4s'."""
    if not raw:
        return None
    match = _DURATION.fullmatch(raw.strip())
    if not match or not any(match.groups()):
        return None
    minutes = float(match.group(1) or 0)
    seconds = float(match.group(2) or 0)
    total = minutes * 60 + seconds
    return total if total > 0 else None


class TokenBucket:
    """What one model had left, as last reported by that model."""

    def __init__(self) -> None:
        self.remaining_tokens: int | None = None
        self.remaining_requests: int | None = None
        self._measured_at: float | None = None
        self._ttl: float = DEFAULT_TTL_SECONDS

    # --- measurement --------------------------------------------------------

    def update_from_headers(self, headers) -> None:
        """Seed from a response. Unparsable or absent values are left alone."""
        changed = False

        tokens = _parse_int(headers.get("x-ratelimit-remaining-tokens"))
        if tokens is not None:
            self.remaining_tokens = tokens
            changed = True

        requests = _parse_int(headers.get("x-ratelimit-remaining-requests"))
        if requests is not None:
            self.remaining_requests = requests
            changed = True

        if changed:
            self._measured_at = _now()
            # Prefer the server's own window over our default.
            reset = _parse_duration(headers.get("x-ratelimit-reset-tokens"))
            self._ttl = min(
                MAX_TTL_SECONDS,
                max(DEFAULT_TTL_SECONDS, reset + DEFAULT_TTL_SECONDS)
                if reset is not None
                else DEFAULT_TTL_SECONDS,
            )

    @property
    def is_stale(self) -> bool:
        """True when the last reading is too old to act on."""
        if self._measured_at is None:
            return True
        return (_now() - self._measured_at) > self._ttl

    @property
    def measured_age_seconds(self) -> float | None:
        if self._measured_at is None:
            return None
        return max(0.0, _now() - self._measured_at)

    # --- decisions ----------------------------------------------------------

    def can_afford(self, tokens: int) -> bool:
        """Whether a call of roughly this size should be attempted.

        An unmeasured *or stale* bucket answers yes. A cold start must not be
        blocked by a budget nothing has observed, and a lapsed reading must not
        become a permanent veto — the probe call is what re-measures it.
        """
        if self.is_stale:
            return True
        if self.remaining_requests is not None and self.remaining_requests <= 0:
            return False
        if self.remaining_tokens is None:
            return True
        return self.remaining_tokens >= tokens

    def reserve(self, tokens: int) -> None:
        """Debit locally, covering the gap between sending and the next header.

        Deliberately does not refresh the measurement timestamp: a local guess
        is not a measurement, and treating it as one would extend the life of a
        reading the server never confirmed.
        """
        if self.remaining_tokens is not None:
            self.remaining_tokens = max(0, self.remaining_tokens - tokens)
        if self.remaining_requests is not None:
            self.remaining_requests = max(0, self.remaining_requests - 1)

    def snapshot(self) -> dict:
        age = self.measured_age_seconds
        return {
            "remaining_tokens": self.remaining_tokens,
            "remaining_requests": self.remaining_requests,
            "measured_age_seconds": None if age is None else round(age, 1),
            "stale": self.is_stale,
        }


class BucketRegistry:
    """One bucket per model id, created on first use."""

    def __init__(self) -> None:
        self._buckets: dict[str, TokenBucket] = {}

    def get(self, model_id: str) -> TokenBucket:
        bucket = self._buckets.get(model_id)
        if bucket is None:
            bucket = TokenBucket()
            self._buckets[model_id] = bucket
        return bucket

    def snapshot(self) -> dict[str, dict]:
        return {k: v.snapshot() for k, v in self._buckets.items()}
