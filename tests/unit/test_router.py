import pytest

from agentflow.errors import AllModelsUnavailableError
from agentflow.llm.models import ModelTier
from agentflow.llm.router import ModelRouter
from agentflow.travel.schemas import TRIP_INTAKE_SCHEMA

MSG = [{"role": "user", "content": "x"}]


# --- structured output -------------------------------------------------------

async def test_structured_output_returns_parsed_dict(fake_groq, fake_db):
    router = ModelRouter(fake_db, transport=fake_groq)
    intake = await router.chat_structured(
        MSG, schema=TRIP_INTAKE_SCHEMA, tier=ModelTier.FAST, max_tokens=800, schema_name="trip_intake"
    )
    assert "destination_city" in intake
    assert isinstance(intake["interests"], list)


async def test_structured_request_sets_strict_json_schema(fake_groq, fake_db):
    router = ModelRouter(fake_db, transport=fake_groq)
    await router.chat_structured(
        MSG, schema=TRIP_INTAKE_SCHEMA, tier=ModelTier.FAST, max_tokens=800, schema_name="trip_intake"
    )
    fmt = fake_groq.last_body()["response_format"]
    assert fmt["type"] == "json_schema"
    assert fmt["json_schema"]["strict"] is True


async def test_malformed_structured_body_raises(fake_groq, fake_db):
    fake_groq.respond_text("openai/gpt-oss-120b", "not json at all")
    fake_groq.respond_text("openai/gpt-oss-20b", "also not json")
    fake_groq.respond_text("qwen/qwen3.8-27b", "still not json")
    router = ModelRouter(fake_db, transport=fake_groq)
    with pytest.raises(AllModelsUnavailableError):
        await router.chat_structured(
            MSG, schema=TRIP_INTAKE_SCHEMA, tier=ModelTier.STRONG, max_tokens=100, schema_name="trip_intake"
        )


# --- failover ----------------------------------------------------------------

async def test_429_falls_back_to_next_model(fake_groq, fake_db):
    fake_groq.fail_next("openai/gpt-oss-120b", status=429, retry_after="2")
    router = ModelRouter(fake_db, transport=fake_groq)
    result = await router.chat(MSG, tier=ModelTier.STRONG, max_tokens=50)
    assert result.model == "openai/gpt-oss-20b"
    assert result.fallback_reason == "rate_limited"


async def test_server_error_falls_back_with_error_reason(fake_groq, fake_db):
    fake_groq.fail_always("openai/gpt-oss-120b", status=500)
    router = ModelRouter(fake_db, transport=fake_groq)
    result = await router.chat(MSG, tier=ModelTier.STRONG, max_tokens=50)
    assert result.model == "openai/gpt-oss-20b"
    assert result.fallback_reason == "error"


async def test_first_choice_records_no_fallback_reason(fake_groq, fake_db):
    router = ModelRouter(fake_db, transport=fake_groq)
    result = await router.chat(MSG, tier=ModelTier.STRONG, max_tokens=50)
    assert result.model == "openai/gpt-oss-120b"
    assert result.fallback_reason is None


async def test_depleted_bucket_skips_model_before_calling(fake_groq, fake_db):
    router = ModelRouter(fake_db, transport=fake_groq)
    router.buckets.get("openai/gpt-oss-120b").update_from_headers(
        {"x-ratelimit-remaining-tokens": "10"}
    )
    result = await router.chat(MSG, tier=ModelTier.STRONG, max_tokens=5000)
    assert result.model == "openai/gpt-oss-20b"
    assert "openai/gpt-oss-120b" not in fake_groq.called_models


async def test_a_stale_depleted_bucket_is_retried_not_excluded_forever(
    fake_groq, fake_db, monkeypatch
):
    """The self-trapping bug: a low reading never refreshed itself.

    A model that reads low is skipped, so it is never called, so no new header
    arrives, so it reads low forever. After a few workflows every model looked
    exhausted and runs failed with "every model in the chain failed" — without
    a single request having been sent.
    """
    import time

    router = ModelRouter(fake_db, transport=fake_groq)
    router.buckets.get("openai/gpt-oss-120b").update_from_headers(
        {"x-ratelimit-remaining-tokens": "10"}
    )
    # Fresh reading: correctly skipped.
    first = await router.chat(MSG, tier=ModelTier.STRONG, max_tokens=5000)
    assert first.model == "openai/gpt-oss-20b"

    # The per-minute window has since reset.
    monkeypatch.setattr(
        "agentflow.llm.buckets._now", lambda: time.monotonic() + 120
    )
    second = await router.chat(MSG, tier=ModelTier.STRONG, max_tokens=5000)
    assert second.model == "openai/gpt-oss-120b"
    assert second.fallback_reason is None


async def test_every_model_stale_does_not_raise(fake_groq, fake_db, monkeypatch):
    import time

    router = ModelRouter(fake_db, transport=fake_groq)
    for model in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"):
        router.buckets.get(model).update_from_headers(
            {"x-ratelimit-remaining-tokens": "1"}
        )
    monkeypatch.setattr(
        "agentflow.llm.buckets._now", lambda: time.monotonic() + 300
    )
    result = await router.chat(MSG, tier=ModelTier.STRONG, max_tokens=5000)
    assert result.model == "openai/gpt-oss-120b"


async def test_all_models_down_raises(fake_groq, fake_db):
    for model in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"):
        fake_groq.fail_always(model, status=500)
    router = ModelRouter(fake_db, transport=fake_groq)
    with pytest.raises(AllModelsUnavailableError):
        await router.chat(MSG, tier=ModelTier.STRONG, max_tokens=50)


async def test_open_breaker_skips_model_without_calling_it(fake_groq, fake_db):
    router = ModelRouter(fake_db, transport=fake_groq)
    breaker = router.breakers["openai/gpt-oss-120b"]
    for _ in range(3):
        breaker.record_failure()
    result = await router.chat(MSG, tier=ModelTier.STRONG, max_tokens=50)
    assert result.model == "openai/gpt-oss-20b"
    assert "openai/gpt-oss-120b" not in fake_groq.called_models


# --- nothing is stored ---------------------------------------------------------

async def test_a_call_writes_nothing_to_the_database(fake_groq, db):
    # Model names, token counts and latency are engine bookkeeping, not travel data:
    # the router keeps its buckets and breakers in memory and writes no record.
    router = ModelRouter(db, transport=fake_groq)
    await router.chat(MSG, tier=ModelTier.FAST, max_tokens=50, purpose="intake")
    await router.chat_structured(
        MSG, schema=TRIP_INTAKE_SCHEMA, tier=ModelTier.FAST, max_tokens=800, schema_name="trip_intake"
    )
    # Every collection of the three databases is still empty: nothing was written anywhere.
    for name in db.collection_names():
        assert await db[name].count_documents({}) == 0, name


async def test_a_call_touches_no_collection_even_on_a_double(fake_groq, fake_db):
    router = ModelRouter(fake_db, transport=fake_groq)
    await router.chat(MSG, tier=ModelTier.FAST, max_tokens=50)
    assert fake_db._collections == {}


async def test_router_works_without_a_database(fake_groq):
    # The router stores nothing, so it needs no database at all.
    router = ModelRouter(None, transport=fake_groq)
    result = await router.chat(MSG, tier=ModelTier.GUARD, max_tokens=10)
    assert result.text


async def test_buckets_seeded_from_response_headers(fake_groq, fake_db):
    router = ModelRouter(fake_db, transport=fake_groq)
    await router.chat(MSG, tier=ModelTier.STRONG, max_tokens=50)
    assert router.buckets.get("openai/gpt-oss-120b").remaining_tokens is not None


async def test_reasoning_effort_passed_through(fake_groq, fake_db):
    router = ModelRouter(fake_db, transport=fake_groq)
    await router.chat(
        MSG, tier=ModelTier.STRONG, max_tokens=50, reasoning_effort="low"
    )
    assert fake_groq.last_body()["reasoning_effort"] == "low"


async def test_the_router_has_no_tool_calling_and_no_accounting():
    router = ModelRouter(None, transport=object())
    assert not hasattr(router, "chat_tools")
    assert not hasattr(router, "_account")
