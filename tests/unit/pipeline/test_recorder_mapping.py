"""The recorder's pure mapping from agent results to stored shapes (no database)."""

from datetime import datetime

from agentflow.agents.base import AgentResult, SourceRef
from agentflow.agents.schemas import PlanTask
from agentflow.agents.verification import VerificationReport
from agentflow.orchestrator.recorder import (
    CHECK_LABELS,
    STEP_BY_TASK_ID,
    clean,
    headline_from,
    leg_summary,
    request_fields,
    route_title,
    source_documents,
    step_key_for,
    step_note,
    step_warnings,
    verification_document,
)
from tests.integration.pipeline.documents import sample_itinerary


def test_task_ids_map_to_the_eight_step_keys():
    assert STEP_BY_TASK_ID == {
        1: "understand", 2: "flights", 3: "hotels", 4: "places",
        5: "itinerary", 6: "booking", 7: "verification", 8: "answer",
    }
    task = PlanTask(task_id=6, description="Book it", assigned_agent="booking_agent")
    assert step_key_for(task) == "booking" and step_key_for(3) == "hotels" and step_key_for(99) is None


def test_the_request_fields_follow_the_documented_shape():
    trip = sample_itinerary()["trip"]
    fields = request_fields(trip, {"origin": {"country_code": "IN"}, "destination": {"timezone": "Asia/Kolkata"}})
    assert fields == {
        "origin": {"city": "Delhi", "iata": "DEL", "country_code": "IN"},
        "destination": {
            "city": "Goa", "iata": "GOI", "country_code": "IN", "lat": 15.4909, "lon": 73.8278,
            "timezone": "Asia/Kolkata",
        },
        "depart_date": "2026-12-20", "return_date": "2026-12-24", "nights": 4, "travellers": 2,
        "budget": {"amount": 60000, "currency": "INR"}, "interests": ["beaches", "seafood"],
        "style": "balanced",
    }
    assert "source_text" not in fields


def test_a_missing_iata_is_stored_as_null_not_as_an_empty_string():
    fields = request_fields({**sample_itinerary()["trip"], "origin_iata": ""})
    assert fields["origin"]["iata"] is None and fields["origin"]["country_code"] is None
    assert fields["destination"]["timezone"] is None


def test_the_title_is_the_route():
    assert route_title(sample_itinerary()["trip"]) == "Delhi → Goa"
    assert route_title({"origin_city": "", "destination_city": "Goa"}) is None


def test_the_headline_for_a_full_plan():
    plan = sample_itinerary()
    assert headline_from(plan) == {
        "flight": {
            "airline": "IndiGo", "outbound_departure": "2026-12-20T06:15",
            "return_departure": "2026-12-24T19:30", "total": 23000, "currency": "INR",
        },
        "hotel": {"name": "Seaside Residency Candolim", "stars": 4.0, "total": 18400, "currency": "INR"},
        "spent": 41400, "remaining": 18600, "within_budget": True,
    }


def test_the_headline_with_one_flight_direction_and_no_hotel():
    plan = sample_itinerary()
    plan["flight"]["inbound"] = None
    plan["hotel"] = None
    headline = headline_from(plan)
    assert headline["flight"]["return_departure"] is None and headline["flight"]["outbound_departure"]
    assert headline["hotel"] is None


def test_the_headline_with_nothing_chosen():
    plan = sample_itinerary()
    plan["flight"], plan["hotel"] = None, None
    assert headline_from(plan)["flight"] is None and headline_from(plan)["hotel"] is None
    assert headline_from({}) == {"flight": None, "hotel": None}


def test_an_over_budget_headline_says_so():
    plan = sample_itinerary()
    plan["budget"] = {**plan["budget"], "remaining": -500, "within_budget": False}
    assert headline_from(plan)["within_budget"] is False and headline_from(plan)["remaining"] == -500


def test_sources_become_numbered_documents():
    assert source_documents([SourceRef(201, "Flights", "https://x.test/f")]) == [
        {"n": 201, "title": "Flights", "url": "https://x.test/f"}
    ]


def test_a_verification_report_becomes_a_labelled_block():
    report = VerificationReport(
        checks={"sources_valid": True, "calculations_consistent": False}, issues=["Calculation disagrees"], review="note"
    )
    block = verification_document(report)
    assert block["passed"] is False
    assert block["checks"] == [
        {"key": "sources_valid", "label": CHECK_LABELS["sources_valid"], "passed": True},
        {"key": "calculations_consistent", "label": CHECK_LABELS["calculations_consistent"], "passed": False},
    ]
    assert block["issues"] == ["Calculation disagrees"] and block["review"] == "note"
    assert isinstance(block["checked_at"], datetime)


def test_a_clean_report_passes_and_an_issue_alone_fails_it():
    assert verification_document(VerificationReport(checks={"sources_valid": True}))["passed"] is True
    assert verification_document(VerificationReport(checks={"sources_valid": True}, issues=["x"]))["passed"] is False
    assert verification_document(None) is None and verification_document({"not": "a report"}) is None


def test_every_check_the_agent_emits_has_a_label():
    assert set(CHECK_LABELS) == {
        "has_material_to_verify", "sources_valid", "upstream_ok", "citations_resolve",
        "all_claims_cited", "calculations_consistent", "claimed_actions_have_tool_results",
    }


def test_a_step_note_is_one_short_line():
    result = AgentResult(summary="Found 4 flights.\nSecond line " + "x" * 500)
    note = step_note("flights", result)
    assert "\n" not in note and len(note) <= 240


def test_the_answer_step_never_stores_the_answer_as_its_note():
    result = AgentResult(summary="# Delhi → Goa\n\n" + "body " * 1000, data={"used_sources": [201, 301]})
    assert step_note("answer", result) == "Wrote your trip summary, citing 2 sources."
    assert step_note("answer", AgentResult(summary="x", data={"used_sources": [201]})) == "Wrote your trip summary, citing 1 source."


def test_a_failed_steps_note_is_its_first_warning():
    failed = AgentResult(status="failed", warnings=["Hotel search failed: LiteAPI returned 503", "second"])
    assert step_note("hotels", failed) == "Hotel search failed: LiteAPI returned 503; second"
    assert step_note("hotels", AgentResult(status="failed")) is None


def test_the_verification_note_counts_what_failed():
    bad = AgentResult(data=VerificationReport(checks={"sources_valid": False, "upstream_ok": True}, issues=["a", "b"]))
    assert step_note("verification", bad) == "1 check(s) failed, 2 issue(s) found."
    assert step_note("verification", AgentResult(data=VerificationReport(checks={"a": True}))) == "All checks passed."


def test_step_warnings_are_bounded_strings():
    result = AgentResult(warnings=["w" * 1000] * 50 + [""])
    stored = step_warnings(result)
    assert len(stored) == 20 and all(len(w) <= 300 for w in stored)


def test_a_leg_summary_defaults_to_skipped():
    assert leg_summary(None) == {"status": "skipped", "message": None}
    assert leg_summary({"status": "failed", "message": "sold out", "provider": "duffel"}) == {
        "status": "failed", "message": "sold out",
    }


def test_a_model_id_in_a_message_is_never_stored():
    text = "every model in the strong chain failed: openai/gpt-oss-120b returned 500, qwen/qwen3.8-27b returned 500"
    assert "gpt-oss" not in clean(text, 300) and "qwen" not in clean(text, 300)
    assert clean("Hotel search failed: LiteAPI returned 503", 300) == "Hotel search failed: LiteAPI returned 503"
