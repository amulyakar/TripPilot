# TripPilot: travel pipeline contract

The single source of truth for the shapes that cross the pipeline's boundaries: what each step hands the next, what the
providers return, what the booking step may and may not do, and what is stored. The code skeleton it points to is
listed in section 10. **A shape changed here must change in the code and in the tests that pin it, and the other way
round.** The database schema is specified in [DATABASE.md](DATABASE.md); this file does not repeat it.

Project root: `D:\Autonomous-Travel-Planner` · Python venv: `.venv\Scripts\python.exe` (Python 3.14) · MongoDB: local
service, databases `tp_users`, `tp_travel` and `tp_planner` (tests use `tp_test_*`, the end-to-end suite `tp_e2e_*`) ·
Frontend: `frontend/` (React 19, Vite, Tailwind, TanStack Query).

Engine: guard → DAG executor → recorder → SSE → verification → PDF. The pipeline is a **fixed eight-task travel DAG**
built in plain code. There is no model-planned graph and no second pipeline.

## 1. The pipeline (fixed DAG)

`agentflow/travel/plan.py: build_trip_plan(text) -> Plan`.

| id | step key | agent (`assigned_agent`) | depends_on | criticality | timeout s | retries | Language model |
|---|---|---|---|---|---|---|---|
| 1 | `understand` | `intake_agent` | – | critical | 60 | 1 | FAST tier, one structured call |
| 2 | `flights` | `flight_agent` | 1 | optional | 90 | 1 | none |
| 3 | `hotels` | `hotel_agent` | 1 | optional | 90 | 1 | none |
| 4 | `places` | `places_agent` | 1 | optional | 90 | 1 | none |
| 5 | `itinerary` | `itinerary_agent` | 2,3,4 | critical | 120 | 1 | STRONG tier, one structured call, deterministic fallback |
| 6 | `booking` | `booking_agent` | 5 | optional | 360 (see below) | **0** | none |
| 7 | `verification` | `verification_agent` | 2,3,4,5,6 | optional | 120 | 1 | none (seven mechanical checks) |
| 8 | `answer` | `response_agent` | 1–7 | critical | 60 | 1 | none (deterministic Markdown) |

Before step 1, a small classifier call (`llama-prompt-guard-2-86m`) screens the request text. A trip therefore makes two
language-model calls (steps 1 and 5) and one classifier call.

`Plan.goal` = a one-line trip summary. Task `description` = a short human label (`"Search flights DEL → GOI"`).
Priorities: 1 for task 1, 2 for 2–4, 3 for 5, 3 for 6, 4 for 7, 5 for 8. Booking has `max_retries=0` so a timeout can
never double-book. With `REVIEW_BEFORE_BOOKING=true` (the default) task 6 books nothing and returns a `pending` result;
the traveller books afterwards with `POST /api/workflows/{id}/book` (section 14). Its timeout is `min(600, max(360, APPROVAL_TIMEOUT_SECONDS + 60))`.

`agentflow/api/views.py` carries a copy of this table (so the read side does not import the write side), and
`tests/unit/test_views.py` fails if the two ever drift.

## 2. Request

`POST /api/workflows {"user_request": "<text>"}`. The frontend trip form composes this sentence (the intake agent
extracts fields from any free text, so a hand-typed request works too):

> Plan a trip from {origin} to {destination}, departing {YYYY-MM-DD} and returning
> {YYYY-MM-DD}, for {n} traveller(s) with a total budget of {CUR} {amount}.
> Interests: {a, b, c}. Style: {cheapest|budget-friendly|luxury}.

The final `Style:` clause is the travel style (section 14.1); a sentence without it means budget-friendly.

A request that is empty, or longer than 8,000 characters, or that the injection screen blocks, is refused with 400.
Intake fails (critical) with a clear warning `Missing: <fields>` when origin, destination, dates or budget cannot be
determined. Past dates, return before departure, more than 9 travellers, more than 21 nights and budget ≤ 0 are
rejected with a specific warning. Currency defaults to INR.

## 3. Per-task output (`AgentResult.data`, serialised by `to_dict()`)

`AgentResult.data` is what the steps hand each other **in memory** during a run. What the HTTP API returns for a stored
trip is rebuilt from `trips`, `itineraries` and `bookings` in these same shapes (DATABASE.md section 5).

Every dict carries `"kind"`. Shapes of `TripRequest`, `FlightLeg`, `HotelOption`, `Place`, `WeatherDay`, `Traveller` are
in `agentflow/travel/models.py`.

| task | `data` |
|---|---|
| 1 intake | `{"kind":"trip","trip": TripRequest}` |
| 2 flights | `{"kind":"flights","outbound":[FlightLeg…≤5],"inbound":[FlightLeg…≤5],"bookable":bool\|null}` (`bookable` = Duffel sandbox has offers for the route; null = not checked) |
| 3 hotels | `{"kind":"hotels","options":[HotelOption…≤8]}` |
| 4 places | `{"kind":"places","food":[Place…],"sights":[Place…],"weather":[WeatherDay…]}` |
| 5 itinerary | **`tests/fixtures/travel/sample_itinerary.json`** (authoritative example) |
| 6 booking | **`tests/fixtures/travel/sample_booking.json`** (authoritative example) |
| 7 verification | `{"checks":{key:bool},"issues":[…],"unverified_claims":[…],"review":str\|null}` (no `kind`) |
| 8 response | the written plan (Markdown) is the step's `summary` in memory and is stored as `itineraries.summary_markdown`; over HTTP it is `workflow.final_answer`, and the task's own `summary` is a short step note. No `data` |

Itinerary payload notes:
* `flight` / `hotel` may be `null` when that provider failed; `budget` then covers what exists.
* `budget`: `spent = flights + hotel`; `remaining = total_budget − spent`;
  `daily_allowance = remaining / days` for food, local transport and activities
  (it is what is left, not a price estimate); `within_budget = remaining >= 0`.
  `flights = (outbound.price + inbound.price) × travellers`.
* `days[].items[].slot` ∈ `morning | afternoon | evening | transit`;
  `kind` ∈ `flight | hotel | sight | food | free`; `place` is a full `Place` dict or `null`.
  An item may reference a place **only by index into the places list** the agent was given,
  so the model cannot invent a venue.
* Money decisions (which flight, which hotel, the totals) are made in code, never by the
  model. The model only arranges days and writes short notes. If the model is unavailable,
  a deterministic arrangement is used and a warning says so.

Booking payload notes:
* `status`: `booked` (every leg the plan includes is booked) | `partial` | `skipped` | `failed` | `pending` (review
  before booking: nothing is booked yet, section 14.2) | `booking` (only while `POST /book` runs, never in a stored result).
  `flight.status` / `hotel.status`: `booked` | `skipped` | `failed` | `pending`; `message` explains skips and failures.
* `sandbox` is `true` when no money moved. The UI shows a SANDBOX badge from this field.
* `flight.reference` = Duffel `booking_reference`; `hotel.confirmation_code` = LiteAPI hotel confirmation code.
* The stored form of a booking is a `bookings` document (DATABASE.md 4.9): `status` is `pending | confirmed | failed |
  cancelled`, and `attempts` lists each offer tried with its outcome (`ok` or `error`) and message.

## 4. Evidence model (so verification, citations and PDF work unchanged)

* Every fact is a `Claim` bound to a `SourceRef`; every computed total is a `Claim` with
  `calculation="a + b = c"` (verification re-evaluates `expr = value`, and the claim
  text must quote that value).
* **Source numbers are `task_id * 100 + i`** (`i` from 1), for example flights task 2 → 201, 202…
  Sources are merged by number across tasks, so parallel tasks must not both use `1`. A finished trip's sources are
  stored as `itineraries.sources` (`{n, title, url}`).
* A task's claims may cite only that task's own `SourceRef`s (verification check 3). The
  itinerary task therefore re-lists the flight/hotel/place sources it cites.
* Source URLs must be browsable `http(s)` links: flights → the Google Flights URL from
  SerpApi; hotels → `HotelOption.map_url`; places → `Place.map_url`; weather → the
  Open-Meteo URL; bookings → the provider's order/booking resource URL.
* Booking claims (`"Booked … reference …"`) are only allowed when a `bookings` record for the trip has
  `status="confirmed"`. Failures are recorded with `status="failed"` and their `attempts`. Never claim a booking that
  has no confirmed record. (Verification's seventh check keeps its original key, `claimed_actions_have_tool_results`.)
* Claims live only for the duration of a run. They are not stored, and the HTTP API returns `claims: []`.

## 5. Final answer (`response_agent`, deterministic Markdown)

Headings in order: `# {Origin} → {Destination}: {n}-day trip`, `## Summary`, `## Flights`,
`## Hotel`, `## Budget` (pipe table), `## Day-by-day plan` (`### Day N — date — title`,
bullets), `## Weather`, `## Bookings` (with `SANDBOX` wording when `sandbox`), then
`## Sources`, `## Unverified claims`, `## Not established`. Inline
citations are `[201]`, `[301]`. Missing parts are stated plainly ("Hotel search failed:
…"), never papered over. The text is stored as `itineraries.summary_markdown`.

## 6. Safety rules (booking)

* Locked to sandboxes by default: `TRAVEL_SANDBOX_ONLY=true` refuses booking unless
  `is_sandbox_duffel_token()` and `is_sandbox_liteapi_key()` (`agentflow/travel/guards.py`)
  both pass, and Duffel's order has `live_mode == false`. Checked in the provider **and** the agent.
* Nothing is booked when `budget.within_budget` is false, when the user cancelled, or when the
  plan has no flight and no hotel.
* Idempotent: collection `bookings`, unique index `(trip_id, kind)`; the booking agent claims a leg by inserting a
  `pending` record before calling the provider, so a retry or re-delivery cannot book twice.
* `REVIEW_BEFORE_BOOKING=true` (default) → the pipeline never books; the traveller's press of Book
  (`POST /api/workflows/{id}/book`) is the approval, and the same booking agent runs with every refusal and guard below
  (`plan_refusal` is shared by the step and the route). `AUTO_BOOK` only matters when review is off.
* `AUTO_BOOK=false` (review off) → `ctx.approvals.request(trip_id, "book_trip", {...summary...})` before booking; a denial or a
  timeout records `booking_denied` in `audit_log` and books nothing.
* Placeholder traveller data (DOB, phone) is allowed only in the sandbox and is reported as a warning.
* Refusals and outcomes are written to `audit_log`: `booking_refused`, `booking_denied`, `booking_confirmed`,
  `booking_failed`.

## 7. Providers

Interfaces and return shapes: `agentflow/travel/providers/base.py`. Never raise; return
`ProviderResponse(ok=False, warnings=[...])`. Keys come from `get_settings()`; never log or
print a key. SerpApi allows 250 searches a month: responses are cached in Mongo
(`provider_cache`, TTL index on `expires_at`, TTL from `PROVIDER_CACHE_TTL_MINUTES`).

| Provider | Class | Base URL | Auth |
|---|---|---|---|
| Open-Meteo | `OpenMeteoGeo`, `OpenMeteoWeather` | geocoding-api.open-meteo.com, api.open-meteo.com, archive-api.open-meteo.com | none |
| Geoapify | `GeoapifyPlaces` | api.geoapify.com | `apiKey=` query |
| SerpApi | `SerpApiFlights` | serpapi.com/search.json `engine=google_flights` | `api_key=` query |
| Duffel | `DuffelFlights` | `DUFFEL_BASE_URL`, header `Duffel-Version: v2` | `Authorization: Bearer duffel_test_…` |
| LiteAPI | `LiteApiHotels` | `LITEAPI_BASE_URL` | header `X-API-Key` |

`agentflow/travel/providers/__init__.py` exports `default_travel_providers(db=None) -> TravelProviders`.

## 8. Wiring (backend)

* `WorkflowExecutor(db, router, bus, approvals, runners, travel, recorder)`: `travel` becomes `AgentContext.travel`;
  `AgentContext.user_id` is also set so booking can use the account holder's name and email. `workflow_id` is the trip id.
* `TripRecorder(db)` (`orchestrator/recorder.py`) is how the executor persists: the `trips` and `itineraries`
  documents, as steps finish. The booking agent writes `bookings` itself (claim, finish, attempts).
* `api/deps.py:get_executor` passes `default_travel_providers(get_db())`.
* `api/routes/workflows.py:_plan_and_run` always calls `build_trip_plan`; there is no other path.
* Reads go through `api/queries/` and are turned into the workflow and task JSON by `api/views.py`.
* Agent names are in `AgentName` in `agentflow/agents/schemas.py`.
* Tests: `tests/fakes/travel.py` exports `make_fake_travel_providers() -> TravelProviders` (scriptable fakes that
  implement the Protocols, with realistic canned data); `tests/fakes/stack.py` builds a fake model router and an
  executor over them.

## 9. Collections (databases `tp_users`, `tp_travel`, `tp_planner`; schema version 2)

Eleven, in three databases (`tp_users` who, `tp_travel` what, `tp_planner` how each plan was made), all about travel or about
how a plan was produced. Full field tables, indexes and validators: [DATABASE.md](DATABASE.md); the structure is code in
`agentflow/db/schema/`.

| Collection | Holds | Written by |
|---|---|---|
| `users` | accounts, profile, preferences, counters | auth routes, the trips repository (counters) |
| `sessions` | one record per signed-in device | `auth/sessions.py` |
| `login_attempts` | failed-sign-in counters (expire) | `auth/ratelimit.py` |
| `audit_log` | security and booking events (expire after 400 days) | `db/repositories/audit.py`, from routes and the booking agent |
| `destinations` | 45 curated cities (reference data) | `scripts/init_db.py`, `scripts/seed_destinations.py` |
| `provider_cache` | cached provider responses (expire) | `travel/cache.py` |
| `trips` | request (with `style`), status, headline, booking state (`pending`/`booking`/...), `latest_run_id`, `planning_state`, verification | route (create), recorder, `orchestrator/review.py` |
| `itineraries` | options, choices, budget, days, weather, sources, written answer | recorder |
| `bookings` | flight and hotel reservations; unique `(trip_id, kind)` | booking agent |
| `runs` | one planning run per trip plan: state, timings, step counts, warning count | `db/repositories/runs.py`, via the trips repository |
| `run_steps` | one document per step of a run (the eight steps): status, attempts, timings, note, warnings | `db/repositories/runs.py` |

Not stored: model names, token counts, prompts, claims, raw provider payloads, tool-call logs, events.

## 10. Code map

| Area | Where |
|---|---|
| The fixed plan | `agentflow/travel/plan.py` |
| Models and JSON schemas for the two model calls | `agentflow/travel/models.py`, `agentflow/travel/schemas.py` |
| Money rules and the calculator | `agentflow/travel/money.py`, `agentflow/travel/calculator.py` |
| Deterministic itinerary builder (also validates the model's arrangement) | `agentflow/travel/builder.py` |
| Evidence and text helpers | `agentflow/travel/evidence.py`, `agentflow/travel/text.py` |
| Sandbox guards | `agentflow/travel/guards.py` |
| Provider cache | `agentflow/travel/cache.py` |
| Providers (Protocols, shared HTTP layer, one file per vendor) | `agentflow/travel/providers/` |
| Curated destinations | `agentflow/travel/data/destinations.json`, `agentflow/db/repositories/destinations.py`, `scripts/seed_destinations.py` |
| The eight agents (and the travel answer) | `agentflow/agents/` (`intake`, `flights`, `hotels`, `places`, `itinerary`, `booking`, `verification`, `response`, `travel_response`; `base`, `schemas`) |
| Executor, recorder, event bus, approvals | `agentflow/orchestrator/` |
| Review before booking: change flight or hotel, book on demand, re-check | `agentflow/orchestrator/review.py`, `agentflow/travel/alternatives.py` |
| The eleven collection specs | `agentflow/db/schema/` |
| Repositories (the write side) | `agentflow/db/repositories/` |
| HTTP app, routes, dependencies | `agentflow/api/main.py`, `agentflow/api/routes/`, `agentflow/api/deps.py` |
| Read layer (queries, workflow and task views, analytics) | `agentflow/api/queries/`, `agentflow/api/views.py` |
| Auth: passwords, tokens, sessions, throttle, profile validation | `agentflow/auth/` |
| Request screen and provider-text quarantine | `agentflow/guard/` |
| Model registry, router, transport | `agentflow/llm/` |
| PDF report | `agentflow/reports/pdf.py` |
| Scripts | `scripts/` (`init_db`, `migrate_to_v2`, `seed`, `seed_destinations`, `start.ps1`, `stop.ps1`, `e2e_server`, `live_contract_check`, `travel_contract_check`) |
| Tests | `tests/unit/`, `tests/integration/`; fakes in `tests/fakes/`; recorded fixtures in `tests/fixtures/` |

## 11. Working rules

* Windows. Use the venv: `.\.venv\Scripts\python.exe -m pytest tests -q`. MongoDB must be running.
* Do not leave servers running after a check. Never commit `.env`.
* Never print, log, or write a secret into a file other than `.env`.
* SerpApi: 250 searches a month on the free plan. Do not loop a live search; the default test suites never make one.
  Other providers: be gentle (a handful of calls). Duffel and LiteAPI sandbox bookings are free; a few are fine.
* Keep the safety guards (section 6) in every place they are checked. A test that mutates a guard should fail.

## 12. As built: where the implementation went beyond or changed this contract

Written after the first end-to-end runs against the live APIs and corrected after the database restructure. Where this
section and an earlier one disagree, this section is right.

**Pipeline and engine**
* `AgentContext` gained `travel`, `user_id`, `upstream_results` (itinerary needs the trip from task 1, but
  `dependency_results` holds direct dependencies only) and `cancelled()`.
* `WorkflowExecutor._emit` is serialised per workflow. Parallel tasks 2, 3 and 4 used to publish events out of `seq`
  order, and the SSE route drops a live event whose `seq` is not above the last one sent, so a task's completion could be
  lost and leave it spinning in the UI.
* Intake treats the origin as essential (`Missing: origin`). Travellers default to 1 and the currency to INR, each with a
  warning. Known cities are read from the `destinations` collection before any provider is called.
* What is stored changed, and what the API returns did not: `totals` is `{}`, each task's `claims` is `[]` and `raw_ref`
  is `null`, because tokens, claims and raw payloads are no longer recorded. `GET /api/agents` is gone.
* A finished trip's events are synthesised from `planning.steps`; a running trip's come from the in-memory bus.
  `llm_call` events no longer exist.

**Verification**
* A trip is checked by code only: the seven mechanical checks, with no model review. In live runs a model asked to
  review a trip invented problems (a "booking with no evidence" that was cited to the order record, a "contradiction" in
  correct arithmetic) and downgraded clean plans to `completed_with_warnings`. A trip therefore makes two
  language-model calls, intake and itinerary, plus the one classifier call that screens the request.
* The seventh check ("every claimed booking is real") is satisfied by a confirmed `bookings` record.

**Flight choice** (the `balanced` style; `cheapest` and `luxury` are in section 14.1)
* Cheapest fare per direction, except that among fares within 10% of the cheapest the outbound that leaves earliest and
  the return that leaves latest win, so a few rupees do not cost the trip a day. The preference only considers
  departures between 05:30 and 23:00.

**Booking**
* The booking task always returns `AgentResult.status == "success"`; the outcome is in `data.status`
  (`booked | partial | skipped | failed`). The executor replaces a failed task's result with a bare failure, which would
  discard the flight reference of a partial booking, so a partial booking ends the workflow as `completed` (and the trip
  as `partially_booked`). The UI must read `data.status`.
* Timeout is `max(360, approval_timeout_seconds + 60)`, capped at 600.
* Sandbox guard: only the providers actually in the plan are checked, so a blank LiteAPI key does not block a
  flight-only plan; if both are in the plan and either key is live, the whole booking is refused. Even with
  `TRAVEL_SANDBOX_ONLY=false`, live keys are refused while traveller date of birth and phone number are placeholders.
  The check runs at the start, again before each provider call, and after the order (`live_mode`, `sandbox`); a
  live-mode response is reported as a loud failure, never as a sandbox success.
* The hotel is not booked if the flight failed. Only a hotel failure after a booked flight gives `partial`.
* Offer fallback: partner-airline sandboxes in Duffel fail often (a 60 s timeout, a 502 `internal_error`, "select another
  offer"), so booking tries up to 3 offers: the closest to the chosen outbound, then Duffel's own test airline (which
  exists so a sandbox booking can always complete), then the next closest. Every failed attempt is kept in the booking's
  `attempts` as an `error` entry with the provider's message, and the successful one as `ok`. This is safe only because
  booking is sandbox-only.
* Idempotency: each leg is claimed by inserting a `pending` record under the unique `(trip_id, kind)` index.
  `confirmed` records are reused on re-run; `failed` records may be reclaimed (their `attempts` stay); a `pending` record
  that never finished is never retried, because the provider may already have booked.
* Denying an approval records `booking_denied` in `audit_log`. The engine does not emit `approval_requested` or set
  `awaiting_approval`; the UI discovers a pending approval by polling.
* `book_trip` approval args: `{action, flight, hotel, plan_total, sandbox}`.

**Data shapes**
* Itinerary `flight` is `{outbound, inbound}` with either side possibly null, and null only when both are missing.
  Booking requires both directions.
* Booking `flight` and `hotel` are always objects. Skipped and failed legs carry only `status` and `message` (sometimes
  `provider`).
* Source numbers: 101 geocoding; 2xx flights; 3xx hotels; 4xx places and weather; 5xx itinerary re-list; 601 flight
  order; 602 hotel booking.
* The final answer has no `## Notes` heading (caveats are folded into Summary), lists only the sources its text cites,
  and neutralises `[ ] < > | backtick` in provider text so it cannot become Markdown links or tags.
* Nothing the pipeline stores or emits for a traveller may use engine vocabulary (models, tokens, prompts, agents, tasks,
  tool calls); a test scans for it.

**Facts about the providers that the UI and docs must respect** (details in `docs/PROVIDERS.md`)
* Duffel sandbox prices are in **EUR** whatever the trip currency, so a booking confirmation can show EUR next to an INR
  budget (`bookings.price.currency` is the provider's). Sandbox schedules are simulated (both legs may share a flight
  number), and the flight booked is a stand-in for the Google Flights fare in the plan.
* LiteAPI sandbox returns the hotel confirmation code `test`.
* Open-Meteo gives no rain probability for "typical weather" days, so `precipitation_probability` can be `null`.

## 14. Travel style, review before booking
<!-- CONTRACT-14-READY -->

The single source of truth for the three traveller-facing changes: a **travel style** (Cheapest, Budget-friendly,
Luxury), **review before booking** (the plan is shown first; nothing is booked until the traveller presses Book) and
**change flight / change hotel** (pick another of the options the plan already searched). Where this section and an
earlier one disagree, this section is right. Everything below is JSON over the existing `/api/workflows` routes; every
route needs the bearer token, and another user's trip is a 404 on every route.

### 14.1 Travel style

`style` is one of `cheapest`, `balanced`, `luxury`. Travellers see **Cheapest**, **Budget-friendly**, **Luxury**
(`balanced` is "Budget-friendly"); the default is `balanced`.

**It travels inside the request sentence.** `POST /api/workflows` still takes only `{"user_request": "<text>"}`. The
sentence of section 2 gets one more final clause, after the optional `Interests:` clause:

> Plan a trip from {origin} to {destination}, departing {YYYY-MM-DD} and returning {YYYY-MM-DD}, for {n} traveller(s)
> with a total budget of {CUR} {amount}. Interests: {a, b, c}. Style: {cheapest|budget-friendly|luxury}.

Exact clause text: ` Style: cheapest.` | ` Style: budget-friendly.` | ` Style: luxury.` (a leading space, then the
clause, then the full stop). The form always sends it; a sentence without the clause means `balanced`. Free text is also
understood when there is no `Style:` clause ("the cheapest possible", "a luxury trip", "five-star", "budget-friendly").
An explicit `Style:` clause always wins over free-text wording and over what the language model returns.

**Where the frontend reads it**

| Where | Field |
|---|---|
| `GET /api/workflows/{id}` and every item of `GET /api/workflows` | `workflow.style`: `"cheapest"`, `"balanced"` or `"luxury"`, always present (derived from the sentence while planning is still running) |
| task 1 `result.data.trip.style` and task 5 `result.data.trip.style` | the same value |
| stored | `trips.request.style` |

**What each style picks** (code, `agentflow/travel/money.py`; the model never sees a price). Only offers priced in the
trip currency and above zero are ever considered, so a sold-out or zero-price option is never picked, in any style.

* `cheapest`: the cheapest flight offer in each direction (no departure-time preference) and the cheapest hotel.
* `balanced`: unchanged from section 12 (cheapest fares with the departure-time preference; the best-rated hotel that
  fits after flights and a 25% daily reserve).
* `luxury`: spends as much of the budget as it allows, with no daily reserve. Among all flight-and-hotel combinations
  whose total is within the budget it takes the best hotel (stars, then guest rating, then price, highest first), then
  for that hotel the most comfortable flights (fewest stops, then shortest total duration, then the most expensive,
  then the earliest departure). If even the cheapest combination does not fit, it falls back to the cheapest flights and
  cheapest hotel, with the warning "Even the cheapest flights and hotel are over the budget; the cheapest were chosen."
  and the usual over-budget handling.

The final answer's Summary and Budget sections carry one plain sentence about the style (for example "Luxury: the best
flights and hotel the budget allows.").

### 14.2 Review before booking

Setting `REVIEW_BEFORE_BOOKING` (environment variable; default **true**; `Settings.review_before_booking`).

* **true:** the pipeline still runs all eight steps, but the booking step (task 6) books nothing and asks for no
  approval. It returns a clean *pending* result, the run ends **`completed`** (not with warnings), verification and the
  answer treat it as "nothing booked yet", and the trip's stored booking state is `pending`. Booking happens only when
  the traveller calls `POST /api/workflows/{id}/book` (14.5). Pressing Book is the approval, so `AUTO_BOOK` has no
  effect in this mode.
* **false:** exactly the old behaviour: `AUTO_BOOK=true` books during the run, `AUTO_BOOK=false` shows the approval
  prompt. `POST /book` then answers 409 (the booking step already ran).

**Booking states.** The booking step's `result.data.status` (task 6) and the new `workflow.booking_status` use one
vocabulary:

| value | meaning | who sets it |
|---|---|---|
| `pending` | not booked yet; the plan can be changed and booked | the pipeline, in review mode |
| `booking` | a booking started by `POST /book` is running | `POST /book` |
| `booked` | every leg the plan includes is booked | the booking agent |
| `partial` | one leg is booked, the other could not be | the booking agent |
| `skipped` | nothing was booked, with the reason (over budget, not approved, sandbox guard, nothing to book) | the booking agent |
| `failed` | a provider call failed; nothing is booked | the booking agent |

`pending` result shape (same envelope as `tests/fixtures/travel/sample_booking.json`):

```json
{ "kind": "booking", "sandbox": true, "status": "pending",
  "flight": { "status": "pending", "message": "Not booked yet." },
  "hotel":  { "status": "pending", "message": "Not booked yet." },
  "notes": [] }
```

Leg `status` therefore gains `pending`. The step's one-line summary reads "Not booked yet. Review the plan, then book it
when you are happy." The final answer's `## Bookings` section says the same and makes no booking claim; there is no
SANDBOX banner and no booking warning while a booking is `pending`.

**New fields on `workflow`** (in `GET /api/workflows/{id}` and the `workflow` of `POST /select`; list items carry
`style` and `booking_status` only):

| field | type | meaning |
|---|---|---|
| `style` | string | 14.1 |
| `booking_status` | string or null | one of the table above; `null` while the run has not reached booking, or when the trip failed before it |
| `can_modify` | bool | `POST /select` would be accepted now: the run is finished (`completed`, `completed_with_warnings` or `completed_with_errors`), `booking_status == "pending"`, and alternatives exist |
| `can_book` | bool | `POST /book` would be accepted now: the run is finished, `booking_status == "pending"` **and** the plan is within budget, has a flight or a hotel to book, and the sandbox guard passes |
| `book_blocked_reason` | string or null | only when `booking_status == "pending"` and `can_book` is false: the plain sentence `POST /book` would return, for example `"Nothing was booked: the plan is over budget by INR 1,200."` |

While `booking_status == "booking"` the booking step (task 6) is `status: "running"` with `result: null`; when it ends it
is `success` (the outcome is in `result.data.status`) or `failed`. Poll `GET /api/workflows/{id}` (about every 2
seconds); there is no stream for an on-demand booking.

The trip's own `status` (used by the list and analytics) is unchanged: a pending trip is `planned`; after a booking it
becomes `booked` or `partially_booked`, exactly as for a booking made during the run.

### 14.3 Alternatives (flights and hotels the plan already searched)

`GET /api/workflows/{id}` returns a fourth top-level key, **`alternatives`**, next to `workflow`, `tasks` and `events`
(`POST /select` returns the same four). It is `null` while there is no itinerary or no stored options. It is present in
every booking state (so a booked trip can still show what else existed) but only editable when `workflow.can_modify`.

```json
"alternatives": {
  "currency": "INR",
  "budget": 60000,
  "travellers": 2,
  "nights": 4,
  "editable": true,
  "flights": {
    "outbound": { "selected_id": "o-3f9a1c2e", "options": [ FlightOption, ... ] },
    "inbound":  { "selected_id": "i-77ab01cd", "options": [ FlightOption, ... ] }
  },
  "hotels": { "selected_id": "h-5d21e0aa", "options": [ HotelOption, ... ] }
}
```

`editable` equals `workflow.can_modify`. `selected_id` is `null` only when nothing is selected on that side (the plan
has no flight in that direction, or no hotel). Options are sorted by price, cheapest first (ties: shorter flight, higher
rated hotel). Only offers priced in the trip currency and above zero are listed. There are at most 5 per flight
direction and 8 hotels.

**Ids are stable**: derived from the option's own content (airline, flight number, departure time and price for a
flight; hotel id, offer id, name and price for a hotel), so they survive reloads and re-reads. Prefix `o-` outbound
flight, `i-` return flight, `h-` hotel, then 8 hex characters.

```json
FlightOption = {
  "id": "o-3f9a1c2e", "direction": "outbound",
  "airline": "IndiGo", "flight_number": "6E 6093",
  "origin": "DEL", "destination": "GOI",
  "departure_time": "2026-12-20T06:15", "arrival_time": "2026-12-20T08:50",
  "duration_minutes": 155, "stops": 0,
  "price_per_person": 5400, "price_total": 10800, "currency": "INR",
  "source_url": "https://www.google.com/travel/flights?q=...",
  "selected": true,
  "price_difference": 0,
  "trip_total": 46768.83, "remaining": 13231.17, "within_budget": true,
  "badges": ["cheapest", "fastest"]
}

HotelOption = {
  "id": "h-5d21e0aa", "name": "Baga Beachway", "address": "...", "city": "Goa",
  "stars": 3, "rating": 8.1, "board": "Room only", "room_name": "Standard double", "refundable": true,
  "image_url": "", "map_url": "https://...",
  "price_total": 7164.83, "price_per_night": 1791.21, "currency": "INR",
  "selected": true,
  "price_difference": 0,
  "trip_total": 46768.83, "remaining": 13231.17, "within_budget": true,
  "badges": ["cheapest", "top_rated"]
}
```

* `price_total` of a flight = `price_per_person x travellers` for that direction. A hotel's `price_total` is for the
  whole stay (all rooms), `price_per_night = price_total / nights`.
* `price_difference` = this option's `price_total` minus the **currently selected** option's `price_total` on the same
  side (negative = cheaper, `0` for the selected one; `null` when nothing is selected on that side).
* `trip_total` = flights + hotel if **only this option replaced** the current selection on its side and the rest stayed;
  `remaining` = `budget - trip_total`; `within_budget` = `remaining >= 0`. (Choosing a flight changes only the flight
  figure, the hotel stays as selected, and the other way round.) Over-budget options are listed, not hidden.
* `badges` is a subset of `cheapest`, `fastest` (flights; fastest = shortest duration, then fewest stops) or
  `cheapest`, `top_rated` (hotels; top rated = highest guest rating). Several options can share a badge on a tie.
* Numbers are JSON numbers, whole values without a decimal part, others rounded to 2 places. Nothing about models,
  tokens or prompts appears anywhere.

### 14.4 `POST /api/workflows/{id}/select` (change flight and/or hotel)

Request body (at least one id; ids come from `alternatives`; unknown extra fields are refused):

```json
{ "outbound_id": "o-...", "inbound_id": "i-...", "hotel_id": "h-..." }
```

All three keys are optional strings; send only what changes ("Change flights" sends `outbound_id` and/or `inbound_id`,
"Change hotel" sends `hotel_id`).

| status | when |
|---|---|
| **200** | done. Body = the refreshed `GET /api/workflows/{id}` payload: `{ workflow, tasks, events, alternatives }` |
| 404 `{"detail": "Workflow not found"}` | unknown trip, or another user's trip |
| 404 `{"detail": "Unknown option: <id>"}` | an id that is not in `alternatives` (nothing is changed, even if another id in the body was valid) |
| 409 `{"detail": "<plain sentence>"}` | the run has not finished, or `booking_status` is not `pending` (booking, booked, partial, skipped, failed), or the trip has no stored options |
| 422 | the body is not valid: no id at all, an empty or non-string id, an extra key |

Effects (all in code: **no model call and no provider call**, so it is instant and free):

1. The choice is stored in `itineraries.selection` (it survives a reload) and `trips.headline`.
2. `compute_budget` runs again with the new selection: `budget` (`flights`, `hotel`, `spent`, `remaining`,
   `daily_allowance`, `within_budget`), the itinerary `notes` about budget, and the `trips.warnings` about budget.
   Selecting an option that busts the budget is **allowed**: `within_budget` becomes false, `can_book` false and
   `book_blocked_reason` says why. It is refused later, at booking time, with the existing over-budget sentence.
3. Verification's seven checks run again over the new plan (`tasks[verification]`, `trips.verification`); the run state
   becomes `completed_with_warnings` if an issue appears, else `completed` (an optional-step failure keeps
   `completed_with_errors`).
4. The final answer is rebuilt (`workflow.final_answer`, `itineraries.summary_markdown`): flights, hotel, budget,
   summary and sources reflect the new choice; the day-by-day text is unchanged except that, when the hotel changed, the
   old hotel's name is replaced by the new one wherever the plan text names it.
5. `alternatives` is recomputed (new `selected`, `price_difference`, `trip_total`, `remaining`, `within_budget`).
6. Selecting what is already selected is a no-op that still returns 200.

### 14.5 `POST /api/workflows/{id}/book` (book it now)

No request body (an empty body or `{}` is fine). Owner only. Valid only when the run is finished
(`completed`, `completed_with_warnings`, `completed_with_errors`) **and** `booking_status == "pending"`.

| status | when |
|---|---|
| **202** `{"workflow_id": "<id>", "status": "booking"}` | accepted; the booking now runs in the background |
| 404 `{"detail": "Workflow not found"}` | unknown trip, or another user's trip |
| 409 `{"detail": "<plain sentence>"}` | not allowed now. Wrong state: `"The trip is still being planned."`, `"Booking is already in progress."` (a second click), `"This trip is already booked."`, `"Booking was already attempted for this trip."`, `"This trip has no booking step to run."`. Refused by the safety rules, with the booking agent's own sentence, **nothing sent to any provider and the state left `pending`** so the traveller can change the plan: `"Nothing was booked: the plan is over budget by INR 1,200."`, `"There is no flight or hotel in the plan, so there is nothing to book."`, the sandbox-only refusal (`"Booking was refused: TRAVEL_SANDBOX_ONLY is on and ..."`) |

While it runs: `workflow.booking_status == "booking"`, task 6 is `running` (14.2), and a second `POST /book` is a 409
(`Booking is already in progress.`), never a second booking. The state is claimed with one atomic update
(`pending` to `booking`), each leg is still claimed with the unique `(trip_id, kind)` index, there are no retries, and
the offer fallback and every sandbox guard are unchanged (`agentflow/agents/booking.py`, `agentflow/travel/guards.py`).
It books **the stored selection** (what `/select` last stored) for the stored number of travellers, using the account
holder's name and email as before.

When it finishes (usually 5 to 60 seconds in the sandboxes): the `bookings` records are written, `trips.booking`
becomes `booked`, `partial`, `skipped` or `failed` (with `legs` and `notes` in the shapes of section 12), the trip
`status` becomes `booked` / `partially_booked` / `planned`, verification is recomputed (its seventh check is satisfied
by the confirmed record) and the final answer is rebuilt, so `GET /api/workflows/{id}` shows the real confirmation
details exactly like a run that booked during the pipeline: task 6 `result.data` has the section-3 booking shape
(`status`, `sandbox`, `flight.reference`, `hotel.confirmation_code`, `notes`) and `## Bookings` of `final_answer` lists
them. Audit events: `booking_requested` (the click), then the booking agent's `booking_confirmed`, `booking_failed`
or `booking_refused`. If the process dies mid-booking, the next start turns `booking` into the state the confirmed
records show (or `failed`, "The booking was interrupted by a restart; check the provider dashboard before trying
again"), and never retries a leg that may already have been booked.

### 14.6 Regenerate the whole itinerary

No new endpoint: use the existing `POST /api/workflows/{id}/rerun` (201 `{workflow_id, status: "pending", rerun_of}`).
It plans the stored sentence again as a new trip, so the style (and every other field) is preserved; provider responses
are cached, so it is cheap. The new trip starts with `booking_status == "pending"` in review mode, like any new trip.

### 14.7 Configuration and tests

* `REVIEW_BEFORE_BOOKING` (default true) is in `.env.example`. Tests set it to false in `tests/conftest.py` so the
  pre-existing booking tests keep exercising the booking-in-the-run path; tests of the new behaviour switch it on with
  `set_settings(review_before_booking=True)`. `scripts/e2e_server.py` defaults it to false for the existing Playwright
  stacks and honours the environment variable (`REVIEW_BEFORE_BOOKING=true python -m scripts.e2e_server` for a
  review-mode stack).
* New audit events: `booking_requested`, `selection_changed`.
* Database: `trips.request.style` (string, enum) and `trips.booking.status` accepts `pending` and `booking`
  (DATABASE.md 4.7). Existing databases pick the validator up on the next `python -m scripts.init_db` or API start.
