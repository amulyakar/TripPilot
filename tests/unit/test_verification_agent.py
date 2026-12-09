import pytest

from agentflow.agents.base import AgentResult, Claim, SourceRef
from agentflow.agents.verification import run_verification
from agentflow.db.repositories.bookings import claim, finish
from tests.conftest import good_trip_result, insert_user


@pytest.fixture(autouse=True)
async def _schema(pipeline_db):
    return pipeline_db


def _result(**overrides) -> AgentResult:
    base = dict(
        status="success",
        summary="a summary",
        claims=[],
        sources=[],
        warnings=[],
    )
    base.update(overrides)
    return AgentResult(**base)


# --- clean case --------------------------------------------------------------

async def test_clean_dependencies_verify(ctx_factory):
    result = await run_verification(ctx_factory(deps={1: good_trip_result()}))
    assert result.data.checks["sources_valid"]
    assert result.data.checks["upstream_ok"]
    assert not result.data.issues


async def test_the_review_says_it_was_checked_by_code(ctx_factory):
    result = await run_verification(ctx_factory(deps={1: good_trip_result()}))
    assert result.data.review == "Checked by code: every price has a source, every total adds up, and every booking has a confirmation."


# --- deterministic checks ----------------------------------------------------

@pytest.mark.parametrize(
    "bad_url", ["javascript:alert(1)", "data:text/html,x", "", "ftp://x.test/a"]
)
async def test_non_http_source_flagged(ctx_factory, bad_url):
    dependency = _result(
        claims=[Claim(text="a claim", source_number=1)],
        sources=[SourceRef(1, "Dodgy", bad_url)],
    )
    result = await run_verification(ctx_factory(deps={1: dependency}))
    assert not result.data.checks["sources_valid"]
    assert result.data.issues


async def test_upstream_failure_detected(ctx_factory):
    result = await run_verification(ctx_factory(deps={1: _result(status="failed")}))
    assert not result.data.checks["upstream_ok"]


async def test_uncited_factual_claim_listed_as_unverified(ctx_factory):
    dependency = good_trip_result()
    dependency.claims.append(
        Claim(text="Prices fell 40% last quarter", source_number=None)
    )
    result = await run_verification(ctx_factory(deps={1: dependency}))
    assert any("40%" in c.text for c in result.data.unverified_claims)
    assert not result.data.checks["all_claims_cited"]


async def test_number_contradicting_calculation_flagged(ctx_factory):
    dependency = _result(
        summary="Total is 250",
        claims=[
            Claim(
                text="Total is 250",
                calculation="(25/100)*800=200",
            )
        ],
    )
    result = await run_verification(ctx_factory(deps={1: dependency}))
    assert not result.data.checks["calculations_consistent"]
    assert result.data.issues


async def test_a_calculation_matching_its_text_passes(ctx_factory):
    dependency = _result(
        claims=[Claim(text="(25/100)*800 = 200", calculation="(25/100)*800=200")]
    )
    result = await run_verification(ctx_factory(deps={1: dependency}))
    assert result.data.checks["calculations_consistent"]


async def test_a_calculation_whose_expression_does_not_evaluate_to_its_value(
    ctx_factory,
):
    dependency = _result(claims=[Claim(text="result 999", calculation="2+2=999")])
    result = await run_verification(ctx_factory(deps={1: dependency}))
    assert not result.data.checks["calculations_consistent"]


async def test_claim_citing_a_nonexistent_source_is_flagged(ctx_factory):
    dependency = _result(
        claims=[Claim(text="claims source nine", source_number=9)],
        sources=[SourceRef(1, "Only one", "https://a.test")],
    )
    result = await run_verification(ctx_factory(deps={1: dependency}))
    assert not result.data.checks["citations_resolve"]


def _claims_a_booking() -> AgentResult:
    return _result(
        summary="I have booked the trip and your confirmation number is 12345.",
        claims=[Claim(text="Booking confirmed, reference 12345")],
    )


async def test_claimed_action_without_a_booking_record_is_flagged(ctx_factory):
    result = await run_verification(ctx_factory(deps={1: _claims_a_booking()}))
    assert not result.data.checks["claimed_actions_have_tool_results"]
    assert result.data.issues
    assert any("no confirmed booking is on record" in issue for issue in result.data.issues)


async def test_claimed_action_is_supported_by_a_confirmed_booking_record(ctx_factory, db):
    user = await insert_user(db)
    ctx = ctx_factory(deps={1: _claims_a_booking()})
    await claim(db, trip_id=ctx.workflow_id, user_id=user, kind="flight", provider="duffel", sandbox=True)
    await finish(db, trip_id=ctx.workflow_id, kind="flight", status="confirmed")
    result = await run_verification(ctx)
    assert result.data.checks["claimed_actions_have_tool_results"]
    assert not result.data.issues


@pytest.mark.parametrize("status", ["pending", "failed", "cancelled"])
async def test_a_booking_that_is_not_confirmed_supports_nothing(ctx_factory, db, status):
    user = await insert_user(db)
    ctx = ctx_factory(deps={1: _claims_a_booking()})
    await claim(db, trip_id=ctx.workflow_id, user_id=user, kind="flight", provider="duffel", sandbox=True)
    if status != "pending":
        await finish(db, trip_id=ctx.workflow_id, kind="flight", status=status)
    result = await run_verification(ctx)
    assert not result.data.checks["claimed_actions_have_tool_results"]


async def test_another_trips_booking_supports_nothing(ctx_factory, db):
    user = await insert_user(db)
    await claim(db, trip_id="some-other-trip", user_id=user, kind="flight", provider="duffel", sandbox=True)
    await finish(db, trip_id="some-other-trip", kind="flight", status="confirmed")
    result = await run_verification(ctx_factory(deps={1: _claims_a_booking()}))
    assert not result.data.checks["claimed_actions_have_tool_results"]


# --- never blocks ------------------------------------------------------------

async def test_verification_never_fails_the_task(ctx_factory):
    # Spec 5.4: annotate, never block.
    dependency = good_trip_result()
    dependency.sources = []
    result = await run_verification(ctx_factory(deps={1: dependency}))
    assert result.status == "success"
    assert result.warnings


async def test_no_model_is_ever_asked(ctx_factory, fake_groq):
    # A model asked to review a trip invented problems in live runs; the checks are code.
    result = await run_verification(ctx_factory(deps={1: good_trip_result()}))
    assert result.status == "success"
    assert result.data.checks and all(result.data.checks.values())
    assert fake_groq.call_count_total() == 0


async def test_empty_dependencies_are_reported_not_crashed(ctx_factory):
    result = await run_verification(ctx_factory(deps={}))
    assert result.status == "success"
    assert result.warnings
