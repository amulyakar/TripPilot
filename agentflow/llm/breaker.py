"""A per-model circuit breaker.

Without one, a model that is down gets retried on every task of every
workflow, spending latency and the daily request cap to learn the same thing
repeatedly. After `failure_threshold` consecutive failures the breaker opens
and the router skips that model until the cooldown lapses, then lets a single
trial through.
"""

import time

_DEFAULT_THRESHOLD = 3
_DEFAULT_COOLDOWN = 30.0


def _now() -> float:
    """Indirected so tests can move the clock."""
    return time.time()


class CircuitBreaker:
    def __init__(
        self,
        failure_threshold: int = _DEFAULT_THRESHOLD,
        cooldown_seconds: float = _DEFAULT_COOLDOWN,
    ) -> None:
        self._threshold = failure_threshold
        self._cooldown = cooldown_seconds
        self._failures = 0
        self._opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        """True while calls should be skipped.

        Once the cooldown has lapsed this reports False — the half-open
        trial — without resetting the failure count, so a still-broken model
        re-opens on its next failure instead of getting a fresh three strikes.
        """
        if self._opened_at is None:
            return False
        return (_now() - self._opened_at) < self._cooldown

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self._threshold:
            self._opened_at = _now()

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    @property
    def failures(self) -> int:
        return self._failures
