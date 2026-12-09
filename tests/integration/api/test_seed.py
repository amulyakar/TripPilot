"""The seed script must produce accounts that actually work, and demo trips that are real.

The regression this guards against is subtle and was found by the end-to-end suite, not
by any unit test: the demo accounts were written straight into MongoDB with `.local`
email addresses, which the API's own email validator refuses. They existed, they looked
right in the database, and they could never sign in. For a demo whose first step is
"log in as the demo user", that is a total failure that no amount of backend testing
would have revealed. So the important test here is not "did rows get created" but "can
the seeded credentials log in through the real route".

Demo trips are made only on request (`with_runs`), through the real pipeline on faked
providers, and are read back through the API like any traveller's trips.
"""

import pytest
from bson import ObjectId

from scripts import seed as seed_module
from scripts.seed import ACCOUNTS, ADMIN_PASSWORD, DEMO_EMAIL, DEMO_PASSWORD, seed
from tests.fakes.stack import make_fake_stack


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def log_in(stack, email: str, password: str) -> str:
    response = await stack.http.post("/api/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


# --- accounts -------------------------------------------------------------------------------


async def test_seed_creates_the_demo_accounts(db):
    summary = await seed(db, quiet=True)
    assert summary["accounts"] == len(ACCOUNTS)
    assert await db.users.count_documents({"role": "admin"}) == 1
    assert await db.users.count_documents({"role": "user"}) == 2


async def test_seed_is_idempotent(db):
    await seed(db, quiet=True)
    before = await db.users.count_documents({})
    await seed(db, quiet=True)
    assert await db.users.count_documents({}) == before


async def test_seeded_users_have_the_current_shape(db):
    await seed(db, quiet=True)
    user = await db.users.find_one({"email": DEMO_EMAIL})
    assert user["status"] == "active"
    assert user["schema_version"] == 2
    assert {"profile", "preferences", "stats"} <= set(user)
    assert user["password_hash"].startswith("$argon2")


@pytest.mark.parametrize("account", ACCOUNTS, ids=lambda a: a["email"])
async def test_every_seeded_account_can_log_in_through_the_api(stack, account):
    await seed(stack.db, quiet=True)
    response = await stack.http.post(
        "/api/auth/login", json={"email": account["email"], "password": account["password"]}
    )
    assert response.status_code == 200, response.text
    assert response.json()["user"]["email"] == account["email"]


async def test_the_seeded_admin_reaches_the_admin_api(stack):
    await seed(stack.db, quiet=True)
    token = await log_in(stack, "admin@trippilot.app", ADMIN_PASSWORD)
    assert (await stack.http.get("/api/admin/users", headers=bearer(token))).status_code == 200
    assert (await stack.http.get("/api/admin/health", headers=bearer(token))).status_code == 200


async def test_the_seeded_demo_user_is_not_an_admin(stack):
    await seed(stack.db, quiet=True)
    token = await log_in(stack, DEMO_EMAIL, DEMO_PASSWORD)
    assert (await stack.http.get("/api/admin/users", headers=bearer(token))).status_code == 403


@pytest.mark.parametrize("account", ACCOUNTS, ids=lambda a: a["email"])
def test_no_seeded_address_uses_a_reserved_domain(account):
    # `.local` and `localhost` are special-use names the validator refuses.
    assert not account["email"].endswith((".local", ".localhost", "@localhost"))


# --- demo trips: off unless asked --------------------------------------------------------------


async def test_a_plain_seed_makes_no_trips_and_runs_no_pipeline(db):
    class Forbidden:
        async def run(self, *_a, **_k):
            raise AssertionError("the pipeline must not run without --with-runs")

    summary = await seed(db, quiet=True, executor=Forbidden())
    assert summary["trips_run"] == 0
    for collection in ("trips", "itineraries", "bookings"):
        assert await db[collection].count_documents({}) == 0, collection


def test_the_cli_flag_is_opt_in():
    import inspect

    assert "--with-runs" in inspect.getsource(seed_module.main)
    assert inspect.signature(seed).parameters["with_runs"].default is False


def test_the_sample_requests_look_like_the_trip_form_and_are_in_the_future():
    from datetime import date

    from agentflow.travel.text import quick_parse

    requests = seed_module.trip_sample_requests(date(2030, 1, 1))
    assert len(requests) == 2
    for text in requests:
        parsed = quick_parse(text)
        assert parsed["origin_city"] and parsed["destination_city"]
        assert parsed["depart_date"] > "2030-01-01"
        assert parsed["return_date"] > parsed["depart_date"]
        assert parsed["currency"] == "INR" and parsed["travellers"] == 2


# --- demo trips: real runs ----------------------------------------------------------------------


async def test_with_runs_plans_real_trips_for_the_demo_user(db):
    _router, executor = make_fake_stack(db)
    summary = await seed(db, with_runs=True, executor=executor, quiet=True)
    assert summary["trips_run"] == 2

    demo = await db.users.find_one({"email": DEMO_EMAIL})
    demo_id = str(demo["_id"])
    trips = await db.trips.find({"user_id": demo_id}).to_list(10)
    assert len(trips) == 2
    assert await db.trips.count_documents({}) == 2, "only the demo account gets trips"

    for trip in trips:
        # A fabricated row would have none of this: a finished run, a plan, and the plan's sources.
        assert trip["planning_state"].startswith("completed"), trip["planning_state"]
        # How it was planned is in the planner database: one finished run of eight steps.
        run = await db.runs.find_one({"_id": ObjectId(trip["latest_run_id"])})
        assert run["state"] == trip["planning_state"] and run["finished_at"] is not None
        assert await db.run_steps.count_documents({"run_id": trip["latest_run_id"]}) == 8
        assert trip["request"]["destination"]["city"]
        itinerary = await db.itineraries.find_one({"trip_id": str(trip["_id"])})
        assert itinerary is not None and itinerary["days"] and itinerary["sources"]
        assert itinerary["summary_markdown"]
    assert demo["stats"]["trips"] == 2, "the trips repository keeps the user's counter"


async def test_demo_trips_are_booked_in_the_sandbox_with_the_fakes(db):
    _router, executor = make_fake_stack(db)
    await seed(db, with_runs=True, executor=executor, quiet=True)
    assert await db.bookings.count_documents({"status": "confirmed"}) >= 2
    async for booking in db.bookings.find({}):
        assert booking["sandbox"] is True


async def test_runs_are_skipped_when_the_demo_account_already_has_trips(db):
    _router, executor = make_fake_stack(db)
    await seed(db, with_runs=True, executor=executor, quiet=True)
    summary = await seed(db, with_runs=True, executor=executor, quiet=True)
    assert summary["trips_run"] == 0
    assert await db.trips.count_documents({}) == 2


async def test_demo_trips_read_back_through_the_api_like_anyone_elses(stack):
    _router, executor = make_fake_stack(stack.db)
    await seed(stack.db, with_runs=True, executor=executor, quiet=True)
    token = await log_in(stack, DEMO_EMAIL, DEMO_PASSWORD)

    page = (await stack.http.get("/api/workflows", headers=bearer(token))).json()
    assert page["total"] == 2
    assert all(item["status"].startswith("completed") for item in page["items"])
    assert all(item["final_answer"] for item in page["items"])

    trip_id = page["items"][0]["workflow_id"]
    detail = (await stack.http.get(f"/api/workflows/{trip_id}", headers=bearer(token))).json()
    assert [t["task_id"] for t in detail["tasks"]] == list(range(1, 9))
    kinds = {t["task_id"]: (t["result"]["data"] or {}).get("kind") for t in detail["tasks"]}
    assert kinds[1] == "trip" and kinds[5] == "itinerary" and kinds[6] == "booking"
    assert detail["events"][0]["type"] == "workflow_started"
    assert detail["events"][-1]["type"] == "workflow_finished"

    pdf = await stack.http.get(f"/api/workflows/{trip_id}/report.pdf", headers=bearer(token))
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    summary = (await stack.http.get("/api/analytics/summary", headers=bearer(token))).json()
    assert summary["trips"] == 2
    assert summary["booked"] + summary["planned"] + summary["partially_booked"] == 2


async def test_a_failed_demo_run_is_recorded_not_raised(db):
    class Crashing:
        async def run(self, *_a, **_k):
            raise RuntimeError("provider exploded")

        async def finish_without_running(self, trip_id, status, reason):
            await db.runs.update_one({"trip_id": trip_id}, {"$set": {"state": status}})
            await db.trips.update_one(
                {"_id": ObjectId(trip_id)}, {"$set": {"planning_state": status, "status": status}}
            )

    summary = await seed(db, with_runs=True, executor=Crashing(), quiet=True)
    assert summary["trips_run"] == 0
    assert [t["planning_state"] async for t in db.trips.find({})] == ["failed", "failed"]
    assert [r["state"] async for r in db.runs.find({})] == ["failed", "failed"]
