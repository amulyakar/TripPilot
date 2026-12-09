"""Review before booking, over HTTP, with the real pipeline on faked providers.

The plan is shown first and nothing is booked until the traveller presses Book
(docs/TRAVEL_CONTRACT.md section 14). These tests run the whole thing: the pipeline in review
mode, then `/select` (change flight or hotel) and `/book` (book it now), and check what the
traveller reads after each step, what is stored, and that no provider is called when none should be.
"""

from __future__ import annotations

import asyncio

import pytest
from bson import ObjectId

from agentflow.db.repositories import trips as trips_repo
from agentflow.api.deps import get_executor
from agentflow.api.main import app
from agentflow.travel import money
from agentflow.travel.evidence import trip_from_request
from tests.conftest import auth, wait_for_workflow
from tests.unit.travel.conftest import request_text

BOOKING_CALLS = ("flight_booking.create_order", "hotels.book")
PROVIDER_PREFIXES = ("flight_search.", "flight_booking.", "hotels.", "places.", "weather.", "geo.")


@pytest.fixture
def executor(client):
    return app.dependency_overrides[get_executor]()


@pytest.fixture
def review(set_settings):
    """Review before booking switched on, as it is by default in production."""
    set_settings(review_before_booking=True)


async def plan(client, db, token, text: str | None = None) -> str:
    created = await client.post(
        "/api/workflows", json={"user_request": text or request_text()}, headers=auth(token)
    )
    assert created.status_code == 201, created.text
    workflow_id = created.json()["workflow_id"]
    await wait_for_workflow(db, workflow_id, timeout=60)
    return workflow_id


async def read(client, token, workflow_id) -> dict:
    response = await client.get(f"/api/workflows/{workflow_id}", headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()


async def wait_for_booking(client, token, workflow_id, timeout: float = 30.0) -> dict:
    """Poll until the booking the traveller started is over, and return the trip."""
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        body = await read(client, token, workflow_id)
        if body["workflow"]["booking_status"] != "booking":
            return body
        await asyncio.sleep(0.05)
    raise AssertionError("the booking did not finish")


def task(body: dict, task_id: int) -> dict:
    return next(t for t in body["tasks"] if t["task_id"] == task_id)


def option(body: dict, side: str, name: str | None = None, **match):
    """An alternative by its position (`side` is outbound, inbound or hotels)."""
    alt = body["alternatives"]
    options = alt["hotels"]["options"] if side == "hotels" else alt["flights"][side]["options"]
    for item in options:
        if all(item.get(k) == v for k, v in match.items()) and (name is None or item.get("name") == name):
            return item
    raise AssertionError(f"no {side} option matching {match} {name}")


def provider_calls(executor) -> int:
    control = executor.travel.hotels._control
    return sum(n for name, n in control.counts.items() if name.startswith(PROVIDER_PREFIXES))


# --- planning in review mode ---------------------------------------------------------------------


async def test_review_mode_plans_everything_and_books_nothing(client, db, user_token, executor, review):
    workflow_id = await plan(client, db, user_token)
    body = await read(client, user_token, workflow_id)
    workflow = body["workflow"]

    assert workflow["status"] == "completed"
    assert workflow["booking_status"] == "pending"
    assert workflow["can_modify"] is True and workflow["can_book"] is True
    assert workflow["book_blocked_reason"] is None
    assert workflow["style"] == "balanced"
    assert workflow["warnings"] == []

    # nothing was booked, and no booking provider was asked
    assert await db.bookings.count_documents({}) == 0
    for call in BOOKING_CALLS:
        assert executor.travel.count(call) == 0

    booking = task(body, 6)["result"]
    assert booking["status"] == "success"
    assert booking["data"] == {
        "kind": "booking",
        "sandbox": True,
        "status": "pending",
        "flight": {"status": "pending", "message": "Not booked yet."},
        "hotel": {"status": "pending", "message": "Not booked yet."},
        "notes": [],
    }
    assert booking["summary"] == "Not booked yet. Review the plan, then book it when you are happy."

    # verification is clean: a pending booking is not a booking claim
    verification = task(body, 7)["result"]["data"]
    assert all(verification["checks"].values()), verification
    assert verification["issues"] == []

    answer = workflow["final_answer"]
    assert "## Bookings\nNot booked yet. Review the plan, then book it when you are happy." in answer
    assert "SANDBOX" not in answer
    assert "Flight: booked" not in answer and "Reference" not in answer
    assert "skipped" not in answer.lower()

    trip = await trips_repo.get(db, workflow_id)
    assert trip["status"] == "planned"
    assert trip["booking"]["status"] == "pending"
    assert trip["planning"]["state"] == "completed"


async def test_review_off_books_during_the_run_as_before(client, db, user_token, executor, set_settings):
    set_settings(review_before_booking=False, auto_book=True)
    workflow_id = await plan(client, db, user_token)
    body = await read(client, user_token, workflow_id)
    assert body["workflow"]["booking_status"] == "booked"
    assert body["workflow"]["can_book"] is False and body["workflow"]["can_modify"] is False
    assert executor.travel.count("flight_booking.create_order") == 1
    assert executor.travel.count("hotels.book") == 1

    refused = await client.post(f"/api/workflows/{workflow_id}/book", headers=auth(user_token))
    assert refused.status_code == 409
    assert refused.json()["detail"] == "This trip is already booked."


async def test_a_trip_is_planned_in_the_requested_style(client, db, user_token, review):
    chosen = {}
    for clause in ("", " Style: cheapest.", " Style: luxury."):
        workflow_id = await plan(client, db, user_token, request_text() + clause)
        body = await read(client, user_token, workflow_id)
        trip = await trips_repo.get(db, workflow_id)
        itinerary = await db.itineraries.find_one({"trip_id": workflow_id})
        style = body["workflow"]["style"]
        assert trip["request"]["style"] == style
        assert task(body, 1)["result"]["data"]["trip"]["style"] == style
        chosen[style] = (itinerary["selection"]["hotel"]["name"], itinerary["budget"]["spent"])
        assert itinerary["budget"]["within_budget"] is True

    assert chosen["balanced"] == ("Seaside Residency Candolim", 41400)
    assert chosen["cheapest"] == ("Baga Beach Rooms", 30200)
    assert chosen["luxury"] == ("Anjuna Heritage Villa", 52000)


async def test_the_final_answer_mentions_the_style_in_one_plain_sentence(client, db, user_token, review):
    for clause, sentence in (
        (" Style: cheapest.", "Cheapest: the lowest-priced flights and hotel available."),
        (" Style: luxury.", "Luxury: the best flights and hotel the budget allows."),
        ("", "Budget-friendly: good value, keeping room in the budget for food and activities."),
    ):
        workflow_id = await plan(client, db, user_token, request_text() + clause)
        answer = (await read(client, user_token, workflow_id))["workflow"]["final_answer"]
        assert answer.count(sentence) == 1


async def test_rerun_keeps_the_style_and_makes_a_fresh_pending_trip(client, db, user_token, review):
    original = await plan(client, db, user_token, request_text() + " Style: luxury.")
    again = await client.post(f"/api/workflows/{original}/rerun", headers=auth(user_token))
    assert again.status_code == 201
    new_id = again.json()["workflow_id"]
    assert new_id != original and again.json()["rerun_of"] == original
    await wait_for_workflow(db, new_id, timeout=60)

    body = await read(client, user_token, new_id)
    assert body["workflow"]["style"] == "luxury"
    assert body["workflow"]["booking_status"] == "pending"
    first = await db.itineraries.find_one({"trip_id": original})
    second = await db.itineraries.find_one({"trip_id": new_id})
    assert second["selection"] == first["selection"]
    assert (await trips_repo.get(db, new_id))["request"]["style"] == "luxury"


# --- alternatives ------------------------------------------------------------------------------------


async def test_alternatives_list_every_option_with_a_comparison(client, db, user_token, review):
    workflow_id = await plan(client, db, user_token)
    body = await read(client, user_token, workflow_id)
    alt = body["alternatives"]

    assert alt["currency"] == "INR" and alt["budget"] == 60000
    assert alt["travellers"] == 2 and alt["nights"] == 4 and alt["editable"] is True
    assert len(alt["flights"]["outbound"]["options"]) == 4
    assert len(alt["flights"]["inbound"]["options"]) == 4
    assert len(alt["hotels"]["options"]) == 7

    hotels = alt["hotels"]["options"]
    assert [h["price_total"] for h in hotels] == sorted(h["price_total"] for h in hotels)
    chosen = next(h for h in hotels if h["selected"])
    assert chosen["name"] == "Seaside Residency Candolim" and alt["hotels"]["selected_id"] == chosen["id"]
    assert chosen["price_difference"] == 0 and chosen["trip_total"] == 41400
    assert chosen["remaining"] == 18600 and chosen["within_budget"] is True
    assert sum(1 for h in hotels if h["selected"]) == 1

    leela = next(h for h in hotels if h["name"] == "The Leela Goa Resort")
    assert leela["price_total"] == 46000 and leela["price_difference"] == 46000 - 18400
    assert leela["trip_total"] == 23000 + 46000 and leela["remaining"] == 60000 - 69000
    assert leela["within_budget"] is False and "top_rated" in leela["badges"]
    cheapest_hotel = next(h for h in hotels if "cheapest" in h["badges"])
    assert cheapest_hotel["name"] == "Baga Beach Rooms" and cheapest_hotel["price_per_night"] == 1800

    out = alt["flights"]["outbound"]["options"]
    selected = next(f for f in out if f["selected"])
    assert selected["flight_number"] == "6E 6093" and selected["price_per_person"] == 5400
    assert selected["price_total"] == 10800 and selected["price_difference"] == 0
    dearer = next(f for f in out if f["flight_number"] == "UK 881")
    assert dearer["price_difference"] == (7200 - 5400) * 2
    assert dearer["trip_total"] == 41400 + (7200 - 5400) * 2
    assert "fastest" in dearer["badges"] and "cheapest" in selected["badges"]

    # no engine vocabulary anywhere in what a traveller reads
    text = str(alt).lower()
    for word in ("token", "prompt", "model", "agent"):
        assert word not in text


async def test_option_ids_are_stable_between_reads(client, db, user_token, review):
    workflow_id = await plan(client, db, user_token)
    first = (await read(client, user_token, workflow_id))["alternatives"]
    second = (await read(client, user_token, workflow_id))["alternatives"]
    assert first == second
    ids = [o["id"] for o in first["hotels"]["options"]]
    assert len(set(ids)) == len(ids) and all(i.startswith("h-") for i in ids)
    assert all(o["id"].startswith("o-") for o in first["flights"]["outbound"]["options"])
    assert all(o["id"].startswith("i-") for o in first["flights"]["inbound"]["options"])


# --- /select ---------------------------------------------------------------------------------------------


async def test_changing_the_hotel_recomputes_everything_without_calling_anyone(
    client, db, user_token, executor, fake_groq, review
):
    workflow_id = await plan(client, db, user_token)
    before = await read(client, user_token, workflow_id)
    cheaper = option(before, "hotels", name="Baga Beach Rooms")
    providers_before, model_before = provider_calls(executor), len(fake_groq.calls)

    response = await client.post(
        f"/api/workflows/{workflow_id}/select", json={"hotel_id": cheaper["id"]}, headers=auth(user_token)
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"workflow", "tasks", "events", "alternatives"}

    # no model, no provider
    assert provider_calls(executor) == providers_before
    assert len(fake_groq.calls) == model_before

    # the money is the money compute_budget gives for the new choice
    itinerary = await db.itineraries.find_one({"trip_id": workflow_id})
    assert itinerary["selection"]["hotel"]["name"] == "Baga Beach Rooms"
    assert itinerary["budget"]["hotel"] == 7200 and itinerary["budget"]["flights"] == 23000
    assert itinerary["budget"]["spent"] == 30200 and itinerary["budget"]["remaining"] == 29800
    assert itinerary["budget"]["daily_allowance"] == round(29800 / 5, 2)
    data = task(body, 5)["result"]["data"]
    assert data["hotel"]["name"] == "Baga Beach Rooms" and data["budget"]["spent"] == 30200

    # the plan text follows
    answer = body["workflow"]["final_answer"]
    assert "Baga Beach Rooms" in answer and "Seaside Residency Candolim" not in answer.split("## Hotel")[1].split("- Other options:")[0]
    assert "INR 30,200" in answer
    day_text = str(itinerary["days"])
    assert "Seaside Residency Candolim" not in day_text and "Baga Beach Rooms" in day_text

    # the checks were re-run and pass
    verification = task(body, 7)["result"]["data"]
    assert all(verification["checks"].values()) and verification["issues"] == []
    assert body["workflow"]["status"] == "completed" and body["workflow"]["warnings"] == []
    assert (await trips_repo.get(db, workflow_id))["headline"]["hotel"]["name"] == "Baga Beach Rooms"

    # alternatives follow the new choice
    selected = next(h for h in body["alternatives"]["hotels"]["options"] if h["selected"])
    assert selected["name"] == "Baga Beach Rooms" and selected["trip_total"] == 30200
    assert body["workflow"]["booking_status"] == "pending" and body["workflow"]["can_book"] is True


async def test_changing_a_flight_updates_the_flight_and_the_day_plan(client, db, user_token, review):
    workflow_id = await plan(client, db, user_token)
    before = await read(client, user_token, workflow_id)
    later = option(before, "outbound", flight_number="UK 881")
    last = option(before, "inbound", flight_number="UK 882")

    response = await client.post(
        f"/api/workflows/{workflow_id}/select",
        json={"outbound_id": later["id"], "inbound_id": last["id"]},
        headers=auth(user_token),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    itinerary = await db.itineraries.find_one({"trip_id": workflow_id})
    flights = itinerary["selection"]["flight"]
    assert flights["outbound"]["flight_number"] == "UK 881" and flights["inbound"]["flight_number"] == "UK 882"
    assert itinerary["budget"]["flights"] == (7200 + 7600) * 2
    assert itinerary["budget"]["spent"] == 29600 + 18400
    assert itinerary["selection"]["hotel"]["name"] == "Seaside Residency Candolim"

    first_day, last_day = itinerary["days"][0], itinerary["days"][-1]
    assert first_day["items"][0]["kind"] == "flight" and "UK 881" in first_day["items"][0]["title"]
    assert last_day["items"][-1]["kind"] == "flight" and "UK 882" in last_day["items"][-1]["title"]
    # arriving in the afternoon: no morning stop remains on day 1
    assert all(i["slot"] != "morning" for i in first_day["items"] if i["kind"] in ("sight", "food", "free"))
    assert "UK 881" in body["workflow"]["final_answer"] and "6E 6093" not in body["workflow"]["final_answer"].split("- Other outbound options:")[0]
    assert all(task(body, 7)["result"]["data"]["checks"].values())


async def test_changing_flights_and_hotel_together(client, db, user_token, review):
    workflow_id = await plan(client, db, user_token)
    before = await read(client, user_token, workflow_id)
    ids = {
        "outbound_id": option(before, "outbound", flight_number="AI 887")["id"],
        "inbound_id": option(before, "inbound", flight_number="SG 8153")["id"],
        "hotel_id": option(before, "hotels", name="Palm Grove Boutique Hotel")["id"],
    }
    response = await client.post(f"/api/workflows/{workflow_id}/select", json=ids, headers=auth(user_token))
    assert response.status_code == 200, response.text

    trip = trip_from_request((await trips_repo.get(db, workflow_id))["request"])
    itinerary = await db.itineraries.find_one({"trip_id": workflow_id})
    expected = (6350 + 6800) * 2 + 12000
    assert itinerary["budget"]["spent"] == expected == 38300
    assert itinerary["budget"]["total_budget"] == trip.budget


async def test_the_choice_survives_a_reload(client, db, user_token, review):
    workflow_id = await plan(client, db, user_token)
    before = await read(client, user_token, workflow_id)
    pick = option(before, "hotels", name="Anjuna Heritage Villa")
    await client.post(f"/api/workflows/{workflow_id}/select", json={"hotel_id": pick["id"]}, headers=auth(user_token))

    again = await read(client, user_token, workflow_id)
    assert again["alternatives"]["hotels"]["selected_id"] == pick["id"]
    assert task(again, 5)["result"]["data"]["hotel"]["name"] == "Anjuna Heritage Villa"
    assert "Anjuna Heritage Villa" in again["workflow"]["final_answer"]
    assert (await db.itineraries.find_one({"trip_id": workflow_id}))["selection"]["hotel"]["name"] == "Anjuna Heritage Villa"


async def test_selecting_what_is_already_selected_changes_nothing(client, db, user_token, review):
    workflow_id = await plan(client, db, user_token)
    before = await read(client, user_token, workflow_id)
    current = before["alternatives"]["hotels"]["selected_id"]
    response = await client.post(
        f"/api/workflows/{workflow_id}/select", json={"hotel_id": current}, headers=auth(user_token)
    )
    assert response.status_code == 200
    after = response.json()
    assert after["workflow"]["final_answer"] == before["workflow"]["final_answer"]
    assert after["alternatives"] == before["alternatives"]


async def test_selecting_an_unknown_option_is_a_404_and_changes_nothing(client, db, user_token, review):
    workflow_id = await plan(client, db, user_token)
    before = await read(client, user_token, workflow_id)
    good = option(before, "hotels", name="Baga Beach Rooms")["id"]

    for body in ({"hotel_id": "h-00000000"}, {"outbound_id": "o-nope"}, {"inbound_id": good}, {"hotel_id": good, "outbound_id": "o-nope"}):
        response = await client.post(f"/api/workflows/{workflow_id}/select", json=body, headers=auth(user_token))
        assert response.status_code == 404, (body, response.text)
        assert response.json()["detail"].startswith("Unknown option: ")

    after = await read(client, user_token, workflow_id)
    assert after["alternatives"] == before["alternatives"]
    assert after["workflow"]["final_answer"] == before["workflow"]["final_answer"]


@pytest.mark.parametrize(
    "body",
    [{}, {"hotel_id": ""}, {"hotel_id": 7}, {"hotel_id": None}, {"colour": "red"}, {"hotel_id": "h-1", "colour": "red"}, [], "text"],
)
async def test_a_bad_select_body_is_a_422(client, db, user_token, review, body):
    workflow_id = await plan(client, db, user_token)
    response = await client.post(f"/api/workflows/{workflow_id}/select", json=body, headers=auth(user_token))
    assert response.status_code == 422


async def test_select_needs_the_owner_and_a_token(client, db, user_token, other_user_token, review):
    workflow_id = await plan(client, db, user_token)
    body = {"hotel_id": "h-00000000"}
    stranger = await client.post(f"/api/workflows/{workflow_id}/select", json=body, headers=auth(other_user_token))
    assert stranger.status_code == 404 and stranger.json()["detail"] == "Workflow not found"
    anonymous = await client.post(f"/api/workflows/{workflow_id}/select", json=body)
    assert anonymous.status_code == 401
    missing = await client.post("/api/workflows/64b0000000000000000000aa/select", json=body, headers=auth(user_token))
    assert missing.status_code == 404


async def test_a_choice_that_busts_the_budget_is_allowed_but_cannot_be_booked(
    client, db, user_token, executor, review
):
    workflow_id = await plan(client, db, user_token)
    before = await read(client, user_token, workflow_id)
    leela = option(before, "hotels", name="The Leela Goa Resort")
    response = await client.post(
        f"/api/workflows/{workflow_id}/select", json={"hotel_id": leela["id"]}, headers=auth(user_token)
    )
    assert response.status_code == 200
    body = response.json()
    workflow = body["workflow"]
    assert task(body, 5)["result"]["data"]["budget"]["within_budget"] is False
    assert workflow["can_book"] is False and workflow["can_modify"] is True
    assert workflow["book_blocked_reason"] == "Nothing was booked: the plan is over budget by INR 9,000."
    assert "**Over budget** by INR 9,000" in workflow["final_answer"]
    assert any("over budget by INR 9,000" in w for w in workflow["warnings"])

    refused = await client.post(f"/api/workflows/{workflow_id}/book", headers=auth(user_token))
    assert refused.status_code == 409
    assert refused.json()["detail"] == "Nothing was booked: the plan is over budget by INR 9,000."
    assert executor.travel.count("flight_booking.create_order") == 0
    assert executor.travel.count("hotels.book") == 0
    assert await db.bookings.count_documents({}) == 0
    # still pending, so the traveller can go back
    again = await read(client, user_token, workflow_id)
    assert again["workflow"]["booking_status"] == "pending"

    cheaper = option(again, "hotels", name="Baga Beach Rooms")
    back = await client.post(
        f"/api/workflows/{workflow_id}/select", json={"hotel_id": cheaper["id"]}, headers=auth(user_token)
    )
    assert back.json()["workflow"]["can_book"] is True
    assert not any("over budget" in w for w in back.json()["workflow"]["warnings"])
    assert "Over budget" not in back.json()["workflow"]["final_answer"]


# --- /book ----------------------------------------------------------------------------------------------------


async def test_book_books_the_reviewed_plan_and_reads_like_a_booked_run(client, db, user_token, executor, review):
    workflow_id = await plan(client, db, user_token)
    before = await read(client, user_token, workflow_id)
    pick = option(before, "hotels", name="Anjuna Heritage Villa")
    await client.post(f"/api/workflows/{workflow_id}/select", json={"hotel_id": pick["id"]}, headers=auth(user_token))

    started = await client.post(f"/api/workflows/{workflow_id}/book", headers=auth(user_token))
    assert started.status_code == 202
    assert started.json() == {"workflow_id": workflow_id, "status": "booking"}

    body = await wait_for_booking(client, user_token, workflow_id)
    workflow = body["workflow"]
    assert workflow["booking_status"] == "booked"
    assert workflow["can_book"] is False and workflow["can_modify"] is False
    assert body["alternatives"]["editable"] is False

    booking = task(body, 6)
    assert booking["status"] == "success"
    data = booking["result"]["data"]
    assert data["kind"] == "booking" and data["status"] == "booked" and data["sandbox"] is True
    assert data["flight"]["status"] == "booked" and data["flight"]["reference"]
    assert data["hotel"]["status"] == "booked" and data["hotel"]["confirmation_code"] is not None
    assert data["hotel"]["hotel_name"] == "Anjuna Heritage Villa"

    answer = workflow["final_answer"]
    assert "**SANDBOX**" in answer and "Flight: booked" in answer and "Hotel: booked" in answer
    assert "Not booked yet" not in answer
    verification = task(body, 7)["result"]["data"]
    assert all(verification["checks"].values()), verification
    assert workflow["status"] == "completed"

    # it booked what was reviewed, once each
    assert executor.travel.count("flight_booking.create_order") == 1
    assert executor.travel.count("hotels.book") == 1
    hotel_call = executor.travel.calls_to("hotels.book")[0]
    assert hotel_call[0][0].name == "Anjuna Heritage Villa"
    rows = {row["kind"]: row async for row in db.bookings.find({"trip_id": workflow_id})}
    assert set(rows) == {"flight", "hotel"} and all(r["status"] == "confirmed" for r in rows.values())
    assert rows["hotel"]["hotel"]["name"] == "Anjuna Heritage Villa"

    trip = await trips_repo.get(db, workflow_id)
    assert trip["status"] == "booked" and trip["booking"]["status"] == "booked"
    assert trip["booking"]["flight_booking_id"] and trip["booking"]["hotel_booking_id"]
    assert [t["role"] for t in trip["travellers"]] == ["lead", "companion"]
    step = next(s for s in trip["planning"]["steps"] if s["key"] == "booking")
    assert step["status"] == "done" and step["finished_at"] is not None

    events = [e["event"] async for e in db.audit_log.find({"trip_id": workflow_id})]
    assert "booking_requested" in events and events.count("booking_confirmed") == 2

    user = await db.users.find_one({"email": "user@test.com"})
    assert user["stats"]["bookings"] == 2


async def test_while_booking_the_step_is_running_and_a_second_press_is_refused(
    client, db, user_token, executor, review
):
    workflow_id = await plan(client, db, user_token)

    gate = asyncio.Event()
    original = executor.travel.flight_booking.create_order

    async def slow_create_order(*args, **kwargs):
        await gate.wait()
        return await original(*args, **kwargs)

    executor.travel.flight_booking.create_order = slow_create_order
    try:
        first = await client.post(f"/api/workflows/{workflow_id}/book", headers=auth(user_token))
        assert first.status_code == 202
        second = await client.post(f"/api/workflows/{workflow_id}/book", headers=auth(user_token))
        assert second.status_code == 409
        assert second.json()["detail"] == "Booking is already in progress."

        body = await read(client, user_token, workflow_id)
        assert body["workflow"]["booking_status"] == "booking"
        assert body["workflow"]["can_book"] is False and body["workflow"]["can_modify"] is False
        running = task(body, 6)
        assert running["status"] == "running" and running["result"] is None

        # the plan cannot be changed while it is booking
        locked = await client.post(
            f"/api/workflows/{workflow_id}/select",
            json={"hotel_id": body["alternatives"]["hotels"]["options"][0]["id"]},
            headers=auth(user_token),
        )
        assert locked.status_code == 409
    finally:
        gate.set()
        executor.travel.flight_booking.create_order = original

    done = await wait_for_booking(client, user_token, workflow_id)
    assert done["workflow"]["booking_status"] == "booked"
    assert await db.bookings.count_documents({"trip_id": workflow_id}) == 2


async def test_two_presses_at_the_same_moment_book_once(client, db, user_token, executor, review):
    workflow_id = await plan(client, db, user_token)
    responses = await asyncio.gather(
        *[client.post(f"/api/workflows/{workflow_id}/book", headers=auth(user_token)) for _ in range(4)]
    )
    assert sorted(r.status_code for r in responses) == [202, 409, 409, 409]
    await wait_for_booking(client, user_token, workflow_id)
    assert executor.travel.count("flight_booking.create_order") == 1
    assert executor.travel.count("hotels.book") == 1
    assert await db.bookings.count_documents({"trip_id": workflow_id}) == 2


async def test_book_after_booked_is_refused(client, db, user_token, review):
    workflow_id = await plan(client, db, user_token)
    await client.post(f"/api/workflows/{workflow_id}/book", headers=auth(user_token))
    await wait_for_booking(client, user_token, workflow_id)

    again = await client.post(f"/api/workflows/{workflow_id}/book", headers=auth(user_token))
    assert again.status_code == 409 and again.json()["detail"] == "This trip is already booked."
    option_id = (await read(client, user_token, workflow_id))["alternatives"]["hotels"]["options"][0]["id"]
    late = await client.post(
        f"/api/workflows/{workflow_id}/select", json={"hotel_id": option_id}, headers=auth(user_token)
    )
    assert late.status_code == 409
    assert "already booked" in late.json()["detail"]


async def test_book_on_a_trip_that_is_still_planning_is_refused(client, db, user_token):
    from tests.support import trip_docs as docs

    user = await db.users.find_one({"email": "user@test.com"})
    trip = await docs.running_trip(str(user["_id"])).insert(db)
    response = await client.post(f"/api/workflows/{trip.trip_id}/book", headers=auth(user_token))
    assert response.status_code == 409
    assert response.json()["detail"] == "The trip is still being planned."


async def test_book_on_someone_elses_trip_is_a_404(client, db, user_token, other_user_token, executor, review):
    workflow_id = await plan(client, db, user_token)
    response = await client.post(f"/api/workflows/{workflow_id}/book", headers=auth(other_user_token))
    assert response.status_code == 404 and response.json()["detail"] == "Workflow not found"
    assert (await client.post(f"/api/workflows/{workflow_id}/book")).status_code == 401
    assert executor.travel.count("flight_booking.create_order") == 0
    assert (await read(client, user_token, workflow_id))["workflow"]["booking_status"] == "pending"


async def test_the_sandbox_guard_refuses_a_live_key_and_sends_nothing(
    client, db, user_token, executor, review, set_settings
):
    workflow_id = await plan(client, db, user_token)
    set_settings(duffel_api_token="duffel_live_not_a_sandbox_key")

    body = await read(client, user_token, workflow_id)
    assert body["workflow"]["can_book"] is False
    assert body["workflow"]["book_blocked_reason"].startswith("Booking was refused: TRAVEL_SANDBOX_ONLY is on")

    refused = await client.post(f"/api/workflows/{workflow_id}/book", headers=auth(user_token))
    assert refused.status_code == 409
    assert "TRAVEL_SANDBOX_ONLY is on" in refused.json()["detail"]
    assert "Nothing was sent to the booking providers" in refused.json()["detail"]
    for call in BOOKING_CALLS:
        assert executor.travel.count(call) == 0
    assert await db.bookings.count_documents({}) == 0
    assert "booking_refused" in [e["event"] async for e in db.audit_log.find({"trip_id": workflow_id})]
    assert (await read(client, user_token, workflow_id))["workflow"]["booking_status"] == "pending"


async def test_the_booking_agent_still_refuses_even_if_the_route_were_bypassed(
    client, db, user_token, executor, review, set_settings
):
    """The guard lives in the agent as well: the background job hits it with a live key."""
    from agentflow.orchestrator import review as review_module

    workflow_id = await plan(client, db, user_token)
    user = await db.users.find_one({"email": "user@test.com"})
    from agentflow.db.repositories import trips as trips_repo

    assert await trips_repo.claim_booking(db, workflow_id, str(user["_id"]))
    set_settings(duffel_api_token="duffel_live_not_a_sandbox_key")
    await review_module.run_booking_job(db, executor.travel, executor.recorder, workflow_id, str(user["_id"]))

    body = await read(client, user_token, workflow_id)
    assert body["workflow"]["booking_status"] == "skipped"
    assert "TRAVEL_SANDBOX_ONLY is on" in task(body, 6)["result"]["data"]["flight"]["message"]
    assert executor.travel.count("flight_booking.create_order") == 0
    assert await db.bookings.count_documents({}) == 0


async def test_a_flight_failure_is_reported_as_failed_and_the_hotel_is_not_booked(
    client, db, user_token, executor, review
):
    from agentflow.travel.models import ProviderResponse

    workflow_id = await plan(client, db, user_token)
    executor.travel.script("flight_booking.create_order", ProviderResponse(ok=False, warnings=["The airline said no."]))
    await client.post(f"/api/workflows/{workflow_id}/book", headers=auth(user_token))
    body = await wait_for_booking(client, user_token, workflow_id)

    assert body["workflow"]["booking_status"] == "failed"
    data = task(body, 6)["result"]["data"]
    assert data["flight"]["status"] == "failed" and "The airline said no." in data["flight"]["message"]
    assert data["hotel"]["status"] == "skipped"
    assert executor.travel.count("hotels.book") == 0
    trip = await trips_repo.get(db, workflow_id)
    assert trip["status"] == "planned"
    # no retries, and the traveller is told plainly
    assert executor.travel.count("flight_booking.create_order") == 3  # three offers tried, once each
    answer = body["workflow"]["final_answer"]
    assert "Flight: failed" in answer and "Flight: booked" not in answer


async def test_a_hotel_failure_after_the_flight_is_a_partial_booking(client, db, user_token, executor, review):
    from agentflow.travel.models import ProviderResponse

    workflow_id = await plan(client, db, user_token)
    executor.travel.script("hotels.book", ProviderResponse(ok=False, warnings=["No rooms left."]))
    await client.post(f"/api/workflows/{workflow_id}/book", headers=auth(user_token))
    body = await wait_for_booking(client, user_token, workflow_id)

    assert body["workflow"]["booking_status"] == "partial"
    assert task(body, 6)["result"]["data"]["flight"]["status"] == "booked"
    trip = await trips_repo.get(db, workflow_id)
    assert trip["status"] == "partially_booked"
    assert "Only part of the trip was booked" in body["workflow"]["final_answer"]


async def test_an_unexpected_error_never_leaves_the_trip_booking(client, db, user_token, executor, review):
    workflow_id = await plan(client, db, user_token)

    async def explode(*args, **kwargs):
        raise RuntimeError("provider exploded")

    executor.travel.flight_booking.find_offers = explode
    await client.post(f"/api/workflows/{workflow_id}/book", headers=auth(user_token))
    body = await wait_for_booking(client, user_token, workflow_id)
    assert body["workflow"]["booking_status"] in ("failed", "skipped")
    assert task(body, 6)["status"] in ("success", "failed")


# --- a restart in the middle of a booking ---------------------------------------------------------------------


async def test_a_restart_during_booking_leaves_what_the_records_show(client, db, user_token, review):
    from agentflow.orchestrator.review import recover_interrupted_bookings

    workflow_id = await plan(client, db, user_token)
    await db.trips.update_one({"_id": ObjectId(workflow_id)}, {"$set": {"booking.status": "booking"}})

    assert await recover_interrupted_bookings(db) == 1
    body = await read(client, user_token, workflow_id)
    assert body["workflow"]["booking_status"] == "failed"
    assert "interrupted by a restart" in str(task(body, 6)["result"]["data"]["notes"])
    assert await recover_interrupted_bookings(db) == 0
