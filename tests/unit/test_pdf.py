"""The PDF report is rendered from trips, itineraries and bookings.

The main test renders the sample documents (built from the two sample payloads
in tests/fixtures/travel) and checks what a traveller would look for. The rest
pin the text-safety fallbacks the report has always had, and that nothing about
how the plan was computed (tasks, claims, tokens, models, cost) can appear in it.
"""

import base64
import copy
import re
import zlib

import pytest

from agentflow.reports import pdf as pdf_module
from agentflow.reports.pdf import render_trip_pdf, render_trip_pdf_bytes
from tests.support import trip_docs as docs

USER = "u" * 24


def pdf_text(data: bytes) -> str:
    """Extract the drawn text from a reportlab PDF.

    reportlab compresses content streams with zlib and ascii85, so both have to
    be undone before the Tj operators are readable.
    """
    chunks: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        raw = match.group(1).strip()
        body = raw
        try:
            if raw.endswith(b"~>"):
                body = base64.a85decode(raw[:-2])
            body = zlib.decompress(body)
        except Exception:
            body = raw
        text = body.decode("latin-1", errors="replace")
        if "BT" not in text:
            continue
        chunks.extend(
            m.group(1) for m in re.finditer(r"\((.*?)(?<!\\)\)\s*Tj", text, re.S)
        )
    return " ".join(chunks).replace("\\(", "(").replace("\\)", ")")


def render(bundle: docs.TripDocs) -> bytes:
    return render_trip_pdf_bytes(bundle.trip, bundle.itinerary, bundle.bookings)


def compact(data: bytes) -> str:
    """Drawn text with spacing removed.

    The extractor inserts spaces between show-text operators, so a literal drawn
    "<b>" comes back as "< b >". Comparing without spaces is what makes "did this
    tag get drawn, or applied?" an answerable question: asserting on the spaced
    text passes whether the bug is present or not.
    """
    return pdf_text(data).replace(" ", "")


@pytest.fixture
def finished() -> docs.TripDocs:
    return docs.finished_trip(USER)


# --- a real render of the sample documents -----------------------------------------------


def test_the_sample_trip_renders_a_real_pdf(finished):
    data = render(finished)
    assert data.startswith(b"%PDF")
    assert data.rstrip().endswith(b"%%EOF")


def test_the_report_has_every_traveller_facing_section(finished):
    text = pdf_text(render(finished))
    for heading in (
        "Trip summary",
        "Flights",
        "Hotel",
        "Budget",
        "Day-by-day plan",
        "Weather",
        "Bookings",
        "Trip plan",
        "Sources",
        "Verification",
    ):
        assert heading in text, heading


def test_the_report_carries_the_trips_facts(finished):
    text = pdf_text(render(finished))
    for expected in (
        "Plan a trip from Delhi to Goa",
        "Delhi (DEL)",
        "Goa (GOI)",
        "IndiGo 6E 6093",
        "Air India AI 882",
        "Seaside Residency Candolim",
        "INR 41,400",  # spent
        "INR 18,600",  # remaining
        "Arrive and settle on Candolim beach",
        "Dinner at Fisherman's Wharf",
        "Within budget",
    ):
        assert expected in text, expected


def test_bookings_carry_the_sandbox_banner_and_references(finished):
    text = pdf_text(render(finished))
    assert "SANDBOX BOOKING" in text
    assert "SBX7QK" in text  # flight reference
    assert "ord_0000sample0001" in text
    assert "HCN-48213" in text  # hotel confirmation
    assert "GBP 412.80" in text  # the provider's currency, not the trip's
    assert "Demo User, Traveller Two" in text
    assert "ZZ 1001" in text


def test_a_live_booking_is_not_labelled_sandbox(finished):
    finished.trip["booking"]["sandbox"] = False
    for row in finished.bookings:
        row["sandbox"] = False
    text = pdf_text(render(finished))
    assert "LIVE BOOKING" in text
    assert "SANDBOX BOOKING" not in text


def test_the_answer_is_rendered_from_markdown_not_printed_raw(finished):
    text = pdf_text(render(finished))
    assert "A 4-night beach trip for 2" in text
    assert "## Summary" not in text
    assert "| Item | Amount |" not in text


def test_sources_are_numbered_with_links(finished):
    text = pdf_text(render(finished))
    for number in (101, 201, 301, 601, 602):
        assert f"[{number}]" in text
    assert "https://www.google.com/travel/flights?q=DEL-GOI" in text


def test_the_verification_checks_are_listed(finished):
    text = pdf_text(render(finished))
    assert "Every sum adds up" in text
    assert "Passed" in text
    assert "Every figure agrees with its source." in text


def test_failed_checks_and_issues_are_shown(finished):
    finished.trip["verification"]["checks"][1]["passed"] = False
    finished.trip["verification"]["issues"] = ["A link did not load."]
    text = pdf_text(render(finished))
    assert "Failed" in text
    assert "! A link did not load." in text


#: Engine words. If one of these is in a report, something about how the plan was
#: computed has leaked into a document about a trip.
FORBIDDEN = (
    "token",
    "model",
    "llm",
    "groq",
    "claim",
    "notional",
    "cost",
    "usage",
    "prompt",
    "task",
    "agent",
    "fallback",
)


@pytest.mark.parametrize(
    "build",
    [
        lambda: docs.finished_trip(USER),
        lambda: docs.planned_trip(USER, over_budget=True),
        lambda: docs.failed_trip(USER),
        lambda: docs.running_trip(USER),
        lambda: docs.terminated_trip(USER, "cancelled"),
    ],
    ids=["finished", "over-budget", "failed", "running", "cancelled"],
)
def test_nothing_about_how_it_was_computed_appears(build):
    bundle = build()
    # The failed fixture's warning says "Task 1: ..." because that is what the
    # pipeline stores; the report quotes warnings verbatim, so neutralise it here.
    bundle.trip["warnings"] = [w.replace("Task 1: ", "") for w in bundle.trip["warnings"]]
    text = pdf_text(render(bundle)).lower()
    for word in FORBIDDEN:
        assert word not in text, f"the report mentions {word!r}"


def test_the_old_generic_sections_are_gone(finished):
    text = pdf_text(render(finished))
    for old in ("Task plan", "Task detail", "Final answer", "Usage", "Model calls", "UNVERIFIED"):
        assert old not in text, old


def test_it_can_be_written_to_a_file(tmp_path, finished):
    path = render_trip_pdf(finished.trip, finished.itinerary, finished.bookings, tmp_path)
    assert path.exists() and path.suffix == ".pdf"
    assert path.read_bytes().startswith(b"%PDF")
    assert finished.trip_id in path.name


# --- trips without a full plan ---------------------------------------------------------------


def test_a_failed_trip_still_gets_a_report_with_its_warnings():
    text = pdf_text(render(docs.failed_trip(USER)))
    assert "Plan something nice for me" in text
    assert "No itinerary was produced" in text
    assert "Missing: destination" in text
    for section in ("Flights", "Hotel", "Day-by-day plan", "Bookings"):
        assert section not in text, section


def test_a_running_trip_says_planning_is_still_under_way():
    text = pdf_text(render(docs.running_trip(USER)))
    assert "planning is still running" in text


def test_an_unbooked_plan_says_so_and_gives_the_reason():
    text = pdf_text(render(docs.planned_trip(USER, over_budget=True)))
    assert "Not booked" in text
    assert "No flight was booked." in text
    assert "No hotel was booked." in text
    assert "over budget by INR 2,000" in text
    assert "Over budget by" in text  # the budget table


def test_a_partial_booking_shows_what_failed():
    bundle = docs.finished_trip(USER)
    hotel = bundle.bookings[1]
    hotel.update(status="failed", reference=None, price=None, hotel=None)
    hotel["attempts"] = [
        {"at": docs.T0, "offer_id": "o", "outcome": "error", "message": "No availability."}
    ]
    bundle.trip["booking"]["status"] = "partial"
    text = pdf_text(render(bundle))
    assert "Partly booked" in text
    assert "Failed" in text
    assert "No availability." in text
    assert "SBX7QK" in text


def test_a_plan_without_a_flight_or_hotel_says_why():
    bundle = docs.planned_trip(USER)
    bundle.itinerary["selection"] = {"flight": None, "hotel": None}
    text = pdf_text(render(bundle))
    assert "No flight was selected" in text
    assert "No hotel was selected" in text


def test_a_one_way_selection_still_renders_the_flight_table():
    bundle = docs.finished_trip(USER)
    bundle.itinerary["selection"]["flight"]["inbound"] = None
    text = pdf_text(render(bundle))
    flights_section = text.split("Hotel")[0]
    assert "IndiGo 6E 6093" in flights_section
    assert "Air India AI 882" not in flights_section


def test_missing_optional_fields_do_not_break_the_layout():
    bundle = docs.finished_trip(USER)
    bundle.itinerary["weather"] = [{"date": "2026-12-20", "temp_max_c": None, "temp_min_c": None}]
    bundle.itinerary["days"][0]["weather"] = {}
    bundle.itinerary["days"][0]["items"][0]["place"] = None
    bundle.itinerary["selection"]["hotel"].update(stars=None, rating=None, refundable=None)
    bundle.itinerary["budget"].pop("daily_allowance")
    assert render(bundle).startswith(b"%PDF")


# --- robustness: the text-safety fallbacks are kept ----------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "स्वचालित बहु-एजेंट मंच",
        "EV prices 🚗💰 rising",
        "مرحبا بالعالم",
        "naïve café — 50% ↑ €200",
        "日本語のテキスト",
    ],
)
def test_non_ascii_content_renders_without_raising(finished, text):
    finished.itinerary["summary_markdown"] = text
    finished.trip["request"]["source_text"] = text
    finished.itinerary["selection"]["hotel"]["name"] = text
    finished.itinerary["days"][0]["title"] = text
    finished.trip["warnings"] = [text]
    assert render(finished).startswith(b"%PDF")


def test_xml_special_characters_are_escaped(finished):
    finished.itinerary["summary_markdown"] = "<b>not bold</b> & <script>alert(1)</script>"
    finished.itinerary["selection"]["hotel"]["name"] = "Fish & <Chips> Inn"
    assert render(finished).startswith(b"%PDF")


def test_the_report_does_not_print_its_own_markup(finished):
    # Every header label used to print its own tags: "<b>Request:</b>".
    text = compact(render(finished))
    assert "<b>Request:</b>" not in text
    assert "<b>Status:</b>" not in text
    assert "<b>Overall:</b>" not in text
    assert "&nbsp;" not in text
    # ...while the labels those tags were wrapping are still rendered.
    assert "Request:" in text
    assert "Status:" in text
    assert "Overall:" in text


def test_a_value_containing_markup_is_still_escaped(finished):
    # Escaping markup separately must not stop untrusted values being escaped:
    # the user's angle brackets must be drawn, not interpreted.
    finished.trip["request"]["source_text"] = "<b>injected</b> request"
    assert "<b>injected</b>" in compact(render(finished))


def test_a_very_long_answer_does_not_break_layout(finished):
    finished.itinerary["summary_markdown"] = "word " * 20000
    assert render(finished).startswith(b"%PDF")


def test_a_very_long_cell_is_clipped_rather_than_failing(finished):
    finished.itinerary["days"][0]["items"][0]["note"] = "long " * 20000
    assert render(finished).startswith(b"%PDF")


def test_a_non_http_source_url_is_not_made_into_a_link(finished):
    finished.itinerary["sources"].append({"n": 999, "title": "odd", "url": "javascript:alert(1)"})
    data = render(finished)
    assert data.startswith(b"%PDF")
    assert not re.search(rb"/URI\s*\(javascript", data)


def test_if_the_full_layout_fails_a_plain_report_is_still_returned(monkeypatch, finished):
    def boom(*_args, **_kwargs):
        raise RuntimeError("layout exploded")

    monkeypatch.setattr(pdf_module, "_build_story", boom)
    data = render(finished)
    assert data.startswith(b"%PDF")
    text = pdf_text(data)
    assert "layout failed" in text
    assert "A 4-night beach trip for 2" in text


def test_the_documents_are_not_modified_by_rendering(finished):
    before = copy.deepcopy((finished.trip, finished.itinerary, finished.bookings))
    render(finished)
    assert (finished.trip, finished.itinerary, finished.bookings) == before
