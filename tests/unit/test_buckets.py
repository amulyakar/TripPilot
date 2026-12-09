import time

from agentflow.llm.breaker import CircuitBreaker
from agentflow.llm.buckets import BucketRegistry, TokenBucket


# --- token buckets -----------------------------------------------------------

def test_bucket_reads_live_headers():
    b = TokenBucket()
    b.update_from_headers(
        {
            "x-ratelimit-remaining-tokens": "500",
            "x-ratelimit-remaining-requests": "10",
        }
    )
    assert b.can_afford(400)
    assert not b.can_afford(5000)


def test_unseeded_bucket_is_optimistic():
    # A cold start must not be blocked by a budget nothing has measured yet.
    assert TokenBucket().can_afford(1000)


def test_reserve_reduces_headroom():
    b = TokenBucket()
    b.update_from_headers({"x-ratelimit-remaining-tokens": "1000"})
    b.reserve(900)
    assert not b.can_afford(500)


def test_exhausted_requests_blocks_regardless_of_tokens():
    b = TokenBucket()
    b.update_from_headers(
        {
            "x-ratelimit-remaining-tokens": "8000",
            "x-ratelimit-remaining-requests": "0",
        }
    )
    assert not b.can_afford(1)


def test_malformed_headers_are_ignored_not_fatal():
    b = TokenBucket()
    b.update_from_headers({"x-ratelimit-remaining-tokens": "not-a-number"})
    assert b.can_afford(1000)


def _advance(monkeypatch, seconds: float) -> None:
    """Move the bucket's clock forward.

    It must be `time.monotonic`, not `time.time`: production `_now()` is
    monotonic, so patching in a wall-clock value jumps roughly 56 years and
    every staleness assertion passes no matter how long the TTL actually is.
    These tests were written that way and proved nothing.
    """
    target = time.monotonic() + seconds
    monkeypatch.setattr("agentflow.llm.buckets._now", lambda: target)


def test_a_stale_reading_is_treated_as_unmeasured(monkeypatch):
    # The bug this pins: a reading only refreshes on a *successful* call, so a
    # model that once read low was refused forever — no call, no new header,
    # no recovery.
    bucket = TokenBucket()
    bucket.update_from_headers({"x-ratelimit-remaining-tokens": "10"})
    assert not bucket.can_afford(5000)

    _advance(monkeypatch, 60)
    assert bucket.can_afford(5000)


def test_a_reading_must_not_outlive_the_rate_limit_window(monkeypatch):
    # Groq's own reset header says the token window is about 4 seconds. A
    # reading still trusted 30 seconds later is a bucket that cannot recover
    # inside a single workflow.
    bucket = TokenBucket()
    bucket.update_from_headers({"x-ratelimit-remaining-tokens": "10"})
    _advance(monkeypatch, 30)
    assert bucket.can_afford(5000)


def test_a_fresh_reading_is_still_trusted(monkeypatch):
    bucket = TokenBucket()
    bucket.update_from_headers({"x-ratelimit-remaining-tokens": "10"})
    _advance(monkeypatch, 1)
    assert not bucket.can_afford(5000)


def test_the_server_reset_header_widens_the_window(monkeypatch):
    bucket = TokenBucket()
    bucket.update_from_headers(
        {"x-ratelimit-remaining-tokens": "10", "x-ratelimit-reset-tokens": "4s"}
    )
    _advance(monkeypatch, 5)
    assert not bucket.can_afford(5000), "still inside the server's stated window"
    _advance(monkeypatch, 40)
    assert bucket.can_afford(5000)


def test_exhausted_requests_also_expire(monkeypatch):
    # The daily request cap resets too; a stale zero must not be permanent.
    bucket = TokenBucket()
    bucket.update_from_headers({"x-ratelimit-remaining-requests": "0"})
    assert not bucket.can_afford(1)

    _advance(monkeypatch, 60)
    assert bucket.can_afford(1)


def test_snapshot_reports_measurement_age(monkeypatch):
    bucket = TokenBucket()
    bucket.update_from_headers({"x-ratelimit-remaining-tokens": "500"})
    assert bucket.snapshot()["measured_age_seconds"] is not None
    assert bucket.snapshot()["stale"] is False

    _advance(monkeypatch, 60)
    assert bucket.snapshot()["stale"] is True


def test_registry_returns_the_same_bucket_per_model():
    reg = BucketRegistry()
    assert reg.get("openai/gpt-oss-120b") is reg.get("openai/gpt-oss-120b")
    assert reg.get("openai/gpt-oss-120b") is not reg.get("openai/gpt-oss-20b")


def test_buckets_are_independent_per_model():
    # Verified 2026-11-12: each Groq model has its own 8000 TPM allowance.
    reg = BucketRegistry()
    reg.get("openai/gpt-oss-120b").update_from_headers(
        {"x-ratelimit-remaining-tokens": "10"}
    )
    assert not reg.get("openai/gpt-oss-120b").can_afford(5000)
    assert reg.get("openai/gpt-oss-20b").can_afford(5000)


# --- circuit breaker ---------------------------------------------------------

def test_breaker_opens_then_half_opens(monkeypatch):
    cb = CircuitBreaker(failure_threshold=3, cooldown_seconds=30)
    for _ in range(3):
        cb.record_failure()
    assert cb.is_open
    monkeypatch.setattr(
        "agentflow.llm.breaker._now", lambda: time.time() + 31
    )
    assert not cb.is_open


def test_breaker_stays_closed_below_threshold():
    cb = CircuitBreaker(failure_threshold=3)
    cb.record_failure()
    cb.record_failure()
    assert not cb.is_open


def test_success_resets_failures():
    cb = CircuitBreaker(failure_threshold=3)
    cb.record_failure()
    cb.record_failure()
    cb.record_success()
    cb.record_failure()
    assert not cb.is_open
