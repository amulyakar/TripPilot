# How TripPilot works

Written for someone who needs to understand or defend this system: a reviewer, an examiner, or whoever maintains it
next. It follows one trip request from submission to answer, then covers how a trip is stored, how live progress
reaches the browser, how sign-in is secured, and the limits, stated plainly.

TripPilot is a **fixed eight-step trip pipeline** (guard, task-graph executor, six travel agents, verification, a
written answer, a PDF) over a **three-database, eleven-collection MongoDB setup** (who, what, how each plan was made) and a React frontend. The exact shapes that cross
step boundaries are in [TRAVEL_CONTRACT.md](TRAVEL_CONTRACT.md); the schema and the reasoning behind it are in
[DATABASE.md](DATABASE.md); the vendor clients are in [PROVIDERS.md](PROVIDERS.md); the frontend is in
[FRONTEND.md](FRONTEND.md).

---

## The shape of it

```
React (Vite)
    |  REST for commands, SSE for live progress
    v
FastAPI
    |-- Auth          JWT access token + rotating refresh token, one session record per device, argon2id, roles
    |-- Guard         prompt-injection classification before anything runs
    |-- Plan          the fixed 8-step trip graph (plain code)
    |-- Orchestrator  asyncio executor: timeouts, retries, partial failure
    |     |-- Recorder     writes the trip and its itinerary as steps finish
    |     `-- Event bus    in memory: live stream + a short history for a reconnecting browser
    |-- Agents        intake, flights, hotels, places, itinerary, booking, verification, response
    |-- Providers     Open-Meteo, SerpApi, Duffel, LiteAPI, Geoapify  (all optional, all non-raising)
    |-- Model router  Groq models in failover chains (in memory)
    |-- Read layer    api/queries + api/views.py: stored trips in, the frontend's JSON out
    |-- Report        PDF built from the stored record
    v
MongoDB (standalone): users, sessions, login_attempts, audit_log, destinations, provider_cache,
                      trips, itineraries, bookings
```

There are two halves. The **write side** (executor, recorder, booking agent, repositories) puts the travel result in
the database. The **read side** (`agentflow/api/queries/` and `agentflow/api/views.py`) reads it back and turns it into
the JSON the frontend was built against: "workflows" and "tasks". The sides share only the document shapes in
DATABASE.md.

---

## A trip request, start to finish

### 1. It arrives

`POST /api/workflows` with `{user_request}`. The caller's identity comes from the verified access token, **never from
the request body**. An earlier version read `user_id` from the body, which let any caller act as any user.

Empty requests and requests over 8,000 characters are refused immediately, before any model call. The frontend trip
form composes one sentence:

> Plan a trip from {origin} to {destination}, departing {YYYY-MM-DD} and returning
> {YYYY-MM-DD}, for {n} traveller(s) with a total budget of {CUR} {amount}.
> Interests: {a, b, c}. Style: {cheapest|budget-friendly|luxury}.

but the intake step extracts the fields from any free text, so a typed request works too ("the cheapest possible",
"a luxury trip"). The final `Style:` clause is the travel style: it decides how the money is spent in step 5 (below).

### 2. The guard reads it first

`llama-prompt-guard-2-86m` classifies the text and returns a bare probability; anything at or above 0.5 is refused with
a clear message and a `trip_blocked` entry in `audit_log`. The classifier's window is 512 tokens, so long input is
**chunked with overlap and every chunk classified**: truncating instead would let a payload sitting past the window
through. If the classifier is unavailable the guard **fails open** and records why (`screening_degraded` in the audit
log). That is a stated trade: a small model having a bad minute should not stop the product accepting work, and the
structural defences on provider text still apply.

### 3. The trip is created, and the plan is fixed

A request that passes the guard becomes a **`run` with eight `pending` steps** (planner database) and a **`trips` document**
(travel database) straight away: status `planning`, `planning_state: queued`, `latest_run_id`, a provisional title ("Delhi → Goa", read from the sentence), and the user's trip
counter goes up by one. The response (`201 {workflow_id, status: "pending"}`) returns at once; the run continues in the
background, and the `workflow_id` is the trip's id.

`build_trip_plan` then returns the same eight tasks every time (`agentflow/travel/plan.py`):

| id | step key | agent | depends on | criticality | timeout | retries |
|---|---|---|---|---|---|---|
| 1 | `understand` | `intake_agent` | none | critical | 60 s | 1 |
| 2 | `flights` | `flight_agent` | 1 | optional | 90 s | 1 |
| 3 | `hotels` | `hotel_agent` | 1 | optional | 90 s | 1 |
| 4 | `places` | `places_agent` | 1 | optional | 90 s | 1 |
| 5 | `itinerary` | `itinerary_agent` | 2, 3, 4 | critical | 120 s | 1 |
| 6 | `booking` | `booking_agent` | 5 | optional | 360 s | **0** |
| 7 | `verification` | `verification_agent` | 2, 3, 4, 5, 6 | optional | 120 s | 1 |
| 8 | `answer` | `response_agent` | 1 to 7 | critical | 60 s | 1 |

With `REVIEW_BEFORE_BOOKING=true` (the default) step 6 books nothing: it returns a *pending* result, the run still ends
`completed`, and the traveller books afterwards (section "Review before booking"). With it off the step behaves as
described in section 8.

Why fixed: a trip needs the same steps every time, so asking a model for a graph would add a failure path (a malformed
or cyclic plan) and buy nothing. Here a bad plan is not possible, and one property that matters a lot is set by
construction: **the booking task has zero retries**, so a timeout can never lead to a second booking. Its timeout is
360 s unless `APPROVAL_TIMEOUT_SECONDS + 60` is larger (capped at 600 s), because a task's timeout wraps the whole
agent, including a human deciding whether to approve.

The text of the request is only used to label the tasks ("Search flights DEL to GOI"). Nothing in planning validates
the trip; that is intake's job. If planning itself fails, the trip is closed as `failed` through the executor, which
also ends the event stream so the page does not wait forever.

### 4. The executor runs the graph, and the recorder writes the result

Plain `asyncio`, not a graph framework. Each pass computes the ready set (tasks whose dependencies are all resolved)
and runs it under a semaphore (`MAX_PARALLEL_TASKS`, default 3), so flights, hotels and places run in parallel after
intake. Four behaviours matter:

**Timeouts are enforced.** Each task runs under `asyncio.wait_for` with its own `timeout_seconds`.

**Retries are bounded** with exponential backoff and jitter, and are per task: booking has none.

**Partial failure is tolerated.** Tasks are `critical` or `optional`. An optional task that fails is *resolved*, not
*blocking*: its dependents run and are told what failed. That is what lets a trip survive a missing hotel provider: the
itinerary is built from what exists, and the answer says what is missing. A critical failure (intake, itinerary,
response) ends the run as `failed`.

**Every transition is published, and its travel result is recorded.** Two destinations, deliberately different:

* **Events go to an in-memory bus** (the live stream, plus a bounded history; see "Live progress"). They are never
  written to the database.
* **The travel result goes to MongoDB through the `TripRecorder`** (`agentflow/orchestrator/recorder.py`). The executor
  tells the recorder what happened; the recorder is the only place that knows where it goes.

What the recorder writes, and when:

| Moment | Written to |
|---|---|
| plan ready, run starts | `runs`: `state: running`, `started_at`; `run_steps`: the eight steps with their labels; then `trips.planning_state: running` |
| a step starts, retries or ends | its `run_steps` document: status, attempts, timestamps, duration, a one-line `note`, `warnings`. Each step is a document of its own, so two steps that finish at the same moment never overwrite each other; `runs.steps_summary` is recounted |
| `understand` ends | `trips.request` (cities, airports, dates, travellers, budget, interests), the route as `title`, the currency on the itinerary |
| `flights`, `hotels`, `places` end | `itineraries.options` (the options considered, a snapshot with the prices seen), `weather`, and the numbered `sources` |
| `itinerary` ends | `itineraries`: `selection`, `budget`, `days`, `weather`, `notes`; and the headline numbers on `trips.headline` for the list |
| `booking` ends | `trips.booking` (outcome, `sandbox`, the ids of the confirmed bookings, notes) and `trips.travellers` |
| `verification` ends | `trips.verification` (the seven checks, issues) |
| `answer` ends | `itineraries.summary_markdown` |
| the run ends | `runs`: `state`, `finished_at`, `duration_ms`, `warning_count`, steps that never started become `skipped` (planner side first); then `trips`: `planning_state`, the trip `status`, warnings; `users.stats.bookings` grows by the confirmed legs |

The **`bookings`** documents are not written by the recorder. The booking agent writes them itself, in the same
idempotent claim that guards against double booking (below); the recorder only summarises them on the trip.

**What is not written, by design:** model names, token counts, prompts, claims, raw provider payloads, tool-call logs,
events. The in-memory results (claims and sources) still flow between agents during a run exactly as before; only what
is persisted changed. **Recording never fails a run:** a failed write is logged and the trip carries on.

**How a run ends.** A run is `completed` when nothing is wrong, `completed_with_warnings` when verification found
something, `completed_with_errors` when an optional step failed, and `failed`, `cancelled` or `interrupted` as named.
The trip's own `status` follows: `booked` when every leg the plan includes is confirmed, `partially_booked` when only
one is, `planned` when an itinerary exists but nothing is booked (waiting for the traveller to press Book, over budget, booking skipped, providers
unavailable), then `failed`, `cancelled` and `interrupted`. If confirmed bookings exist, the trip says so whatever else
went wrong (a crash after booking, a cancel that arrived late).

**A restart.** Execution state is in-process. On startup, every trip still `queued` or `running` belongs to a process
that no longer exists, so it is marked `interrupted`: steps left running become `failed`, steps not yet started become
`skipped`. A booking left `pending` is **deliberately left alone**, because the provider may already have booked.

### 5. Intake: validate in code

One fast structured call extracts the fields; everything after is code, because a model that reads "next weekend"
correctly still cannot be trusted to know the date is in the past. Intake rejects, with a specific warning: missing
origin, destination, dates or budget (`Missing: ...`), a departure date in the past, a return before the departure, more
than 9 travellers, more than 21 nights, and a budget that is not greater than zero. Currency defaults to INR. If the
model is unavailable, the single sentence the trip form composes is read with regular expressions instead, and a
warning says so.

Places are then looked up in the **`destinations` collection** first (45 curated cities, matched by name, alias, slug or
airport code), which gives the coordinates, country, time zone and primary airport of a known city without a single API
call. Only a city the collection does not know falls back to the airport lookup (Duffel) and the geocoder
(Open-Meteo), because hotels and places both need coordinates.

### 6. Flights, hotels, places: providers behind Protocols

Each agent calls a provider through an interface in `agentflow/travel/providers/base.py` and no model is involved.

* Flights come from Google Flights through SerpApi (per-person prices, both directions, up to five options each).
  Separately, Duffel's sandbox is asked whether the route has offers, reported as `bookable`. The two are kept apart on
  purpose: the sandbox has its own fictional fares, and the plan must not pretend they are the real ones.
* Hotels come from LiteAPI as complete room rates for the stay.
* Places come from Geoapify (restaurants and sights, with OpenStreetMap links) and weather from Open-Meteo; dates beyond
  the forecast window get "typical" weather from last year, labelled `is_forecast: false`.

Providers **never raise**: every outcome is a `ProviderResponse(ok, data, warnings, source_url, ...)`. A missing key, a
timeout or a vendor error becomes a warning on the step, and the pipeline continues. Provider responses are cached in
MongoDB (`provider_cache`: a unique `key` plus a TTL index on `expires_at`, lifetime from `PROVIDER_CACHE_TTL_MINUTES`)
because SerpApi's free plan allows only 250 searches a month; two identical concurrent requests share one network call.

The shared HTTP layer retries a transient fault once and **does** honour a vendor's `Retry-After` on a 429. Calls that
create something (a flight order, a hotel booking) are retried only when the vendor provably did not act (a 429, or a
connection that never opened); a timeout or 5xx after the request was sent is never retried, because the booking might
already exist.

### 7. Itinerary: choose in code, arrange with a model, fall back without one

This is the one place a strong model is used, and its job is narrow.

1. **Code decides the money** (`agentflow/travel/money.py`), by the trip's **travel style**. `cheapest` takes the
   cheapest flight in each direction and the cheapest hotel. `luxury` spends as much of the budget as it allows (no
   daily reserve): among the combinations that fit it takes the best hotel (stars, then rating), then the most
   comfortable flights (fewest stops, shortest, then the dearest), and falls back to the cheapest, with a warning, when
   nothing fits. `balanced` (the default, shown as "Budget-friendly") is the original rule: flights: the cheapest
   outbound and the cheapest return, per person; among fares within 10% of the cheapest, the outbound that leaves earliest and the return that leaves latest
   win (departures between 05:30 and 23:00 only). Hotel: the best-rated one whose total fits `budget - flights - 25% of
   the budget` (that quarter is held back for food, transport and activities), else the cheapest hotel. Then
   `spent = flights + hotel`, `remaining = budget - spent`, `daily_allowance = remaining / days`,
   `within_budget = remaining >= 0`. An overrun is reported, never hidden by silently dropping an item. The model never
   sees a price.
2. **The model arranges days.** It is given the usable slots of each day and a **numbered** list of real places, and
   returns which place goes in which slot plus a short title and note. A place is referenced only by its index, so the
   model cannot invent a venue; an index that does not exist is dropped, and a note that quotes a price is blanked.
   Provider text (venue names written by strangers on OpenStreetMap) is quarantine-checked, cleaned and fenced as
   untrusted data before it reaches the prompt.
3. **If the model is down, or returns junk,** a deterministic round-robin of sights and food is used and a warning says
   so. A model outage costs polish, not the trip.

The output is stored in `itineraries` (`selection`, `budget`, `days`, `weather`, `notes`) and served as the `itinerary`
payload (`tests/fixtures/travel/sample_itinerary.json` is the authoritative example): chosen flight and hotel (either
may be `null`), the budget block, weather, and `days[].items[]` with a slot (`morning | afternoon | evening | transit`),
a kind and an optional full place.

### 8. Booking: the one agent that spends money

Every rule here is a refusal first. Nothing is booked unless all of these hold:

* **Sandbox keys.** With `TRAVEL_SANDBOX_ONLY=true` (default) the Duffel token must start with `duffel_test_` and the
  LiteAPI key must be a sandbox key. This is checked in the agent, again immediately before each provider call, and
  again in the provider, and the order Duffel returns must have `live_mode == false`. A guard that lives in one place is
  a guard one refactor can remove.
* The plan is **within budget**, the run was **not cancelled**, and there is **something to book** (a flight or a hotel).
* The leg has **not been booked already** (next section).
* A person **approved** it: with review before booking that is the traveller pressing Book; with it off and
  `AUTO_BOOK=false` it is an approval prompt named `book_trip`, which denies itself after `APPROVAL_TIMEOUT_SECONDS`
  and is audited as `booking_denied`.

What it reports is what happened. Each leg is `booked`, `skipped` or `failed`, and partial success (flight booked, hotel
failed) is reported as exactly that. The hotel is not booked if the flight failed. The partner-airline sandboxes in
Duffel fail often, so booking tries up to three offers (the closest to the chosen outbound, then Duffel's own test
airline, then the next closest) and **keeps every offer tried, with its outcome, in the booking's `attempts`**. The
payload carries `sandbox: true` when no money moved, and the UI, the answer and the PDF label the booking **SANDBOX**
from that field. The task always returns `status="success"` and puts the outcome in `data.status`, because the
executor replaces a failed task's result with a bare failure, which would throw away the order reference of a flight
that *was* booked.

The app does not collect a date of birth or phone number, so passenger details use documented placeholders (the account
holder's name and email are real). That is allowed only in the sandbox: with live keys in play the agent refuses, and in
the sandbox every placeholder is reported as a warning.

### Review before booking: change the plan, then book it

By default the pipeline plans and **does not book** (`REVIEW_BEFORE_BOOKING=true`). The booking step returns a clean
`pending` result ("Not booked yet. Review the plan, then book it when you are happy."), verification and the answer
treat that as "nothing booked yet" (no booking claim, no warning), and the trip is stored with `booking.status:
pending`. Everything after that is in `agentflow/orchestrator/review.py` and works from the stored documents:

* **Alternatives.** The flights and hotels the search already found are listed on `GET /api/workflows/{id}` (`alternatives`)
  with a stable id, the price in the trip currency, how each compares with the current choice and whether the whole trip
  would still fit the budget (`agentflow/travel/alternatives.py`, pure code).
* **Change flight or hotel** (`POST /api/workflows/{id}/select`). Only while `pending`. Code recomputes the money with
  the same `compute_budget`, patches the stored itinerary (selection, totals, the flight and hotel items of the days, the
  hotel name in the plan text), then `refresh_trip` rebuilds the results of the eight steps from what is stored, runs the
  real verification and answer agents over them and stores the new checks, answer and sources. **No model call and no
  provider call**, so it is instant. A choice that busts the budget is allowed and shown as over budget; booking it is
  refused with the usual sentence.
* **Book** (`POST /api/workflows/{id}/book`). The refusals (over budget, nothing to book, the sandbox-only rules) are
  checked first by the booking agent's own `plan_refusal`, and a refused press leaves the trip `pending`. Otherwise one
  atomic update claims `pending` to `booking`, so a double click cannot book twice, and the same `run_booking` code that
  serves the pipeline books the stored selection in the background (the press is the approval). It then records the
  outcome like the pipeline would and refreshes the checks and the answer, so the trip reads exactly like one that booked
  during the run. A restart in the middle is settled at the next start from the confirmed `bookings` records.
* **Regenerate** is the existing `POST /api/workflows/{id}/rerun`: the same sentence (so the same style) planned again as a
  new trip; provider responses are cached.

The exact HTTP contract is [TRAVEL_CONTRACT.md](TRAVEL_CONTRACT.md) section 14.

### 9. Idempotency: one booking per leg, enforced by the database

A read-then-write check ("is it booked? no? book it") loses a race: two deliveries of the same task both pass the read.
So the check is a write. The `bookings` collection has a **unique index on `(trip_id, kind)`**, and the agent *claims* a
leg by inserting a `pending` record first. The database refuses the second insert, so only one caller ever reaches the
provider.

States: `pending` (claimed, outcome not recorded yet), `confirmed`, `failed` (the provider reported that no order was
created, so a retry may claim the leg again, keeping the attempts it recorded) and `cancelled`. A `pending` record that
never finished is left alone **on purpose**: the provider call may have succeeded before the process died, and booking
again could charge twice. That case needs a human to look. Together with `max_retries = 0` on the task and the
no-retry-after-send rule in the HTTP layer, there is no path in which a slow response leads to a second order.

### 10. Verification annotates; it does not block

Seven mechanical checks, with no model involved (a model asked to review a correct trip invented problems in live runs):

* there is something to verify
* sources are real `http(s)` URLs
* no upstream task failed
* every citation resolves to a source that exists
* every factual claim carries a source or a calculation
* stated arithmetic re-evaluates to the stated figure, and the prose quotes that same figure
* any claimed booking (booked, confirmation number, reference) is backed by a **confirmed record in `bookings`**

The last check is the detector for this system's motivating failure: an earlier version's sample report announced a
completed booking with confirmation number 12345. No tool existed, nothing was called, and the model simply wrote it.
Now a booking claim passes only if the database holds a confirmed booking for the trip, so a real booking passes and an
invented one cannot. (The check keeps its original key, `claimed_actions_have_tool_results`.)

Failures **annotate** rather than block: a blocking gate risks breaking a live demo, and silently dropping an
unsupported claim would hide that it was produced. The run completes as `completed_with_warnings`, the claim is flagged
in the answer, and the stored `trips.verification` says what failed.

### 11. The answer is written without a model

`response_agent` produces deterministic Markdown from the structured results: `# Origin to Destination: N-day trip`,
`## Summary`, `## Flights`, `## Hotel`, `## Budget` (a table), `## Day-by-day plan` (`### Day N`), `## Weather`,
`## Bookings` (with SANDBOX wording), then `## Sources`, `## Unverified claims` and `## Not established`. A price, date
or booking reference can only appear if a provider returned it; a model asked to "write up the plan" can round a
price, drop a warning or announce a booking that never happened. Gaps are stated where they occur ("Hotel search
failed: ..."), never smoothed over. Inline citations are source numbers (`[201]` for a flight, `[301]` for a hotel). The
text is stored as `itineraries.summary_markdown`.

### 12. The PDF report

`GET /api/workflows/{id}/report.pdf` renders from the stored record (`trips`, `itineraries`, `bookings`), not from an
agent, so every finished trip has one, and it is built in memory so nothing accumulates on disk. It carries the trip
summary, the flights, the hotel, the budget table, the day-by-day plan, weather, the bookings with a SANDBOX banner, the
written plan **rendered from its Markdown** (headings, bullets and pipe tables, not raw `##`), the numbered sources and
the verification result. It says nothing about how the plan was computed. Text can never crash the render: anything
Helvetica cannot draw uses a system Unicode font, falls back to a plain substitute, and a layout failure falls back to a
minimal plan-only PDF.

---

## The evidence model

Everything agents hand each other during a run is a **claim**: a statement plus either a source number or a calculation.
That is what makes verification mechanical and citation possible.

* Every fact is a `Claim` bound to a `SourceRef`; every computed total is a `Claim` with `calculation="a + b = c"`.
  Verification re-evaluates `expr = value`, and the claim text must quote that value, which is why calculated figures
  are written without thousands separators in claim text.
* **Source numbers are `task_id * 100 + i`** (flights task 2 gives 201, 202; hotels task 3 gives 301). Sources are merged
  by number across tasks, so two parallel tasks that both numbered from 1 would overwrite each other's citations.
* A task's claims may cite only that task's own sources (a verification check), so the itinerary task re-lists the
  flight, hotel and place sources it relies on under its own numbers (5xx).
* Source URLs must be browsable: flights cite the Google Flights page, hotels a map link, places an OpenStreetMap link,
  weather the Open-Meteo URL, bookings the provider's order or booking resource.
* A booking is claimed only when its `bookings` record is `confirmed`. Failures are recorded as `failed`, with their
  `attempts`.
* The claims themselves exist only while a run is in progress. What is stored is their outcome: the numbered `sources`
  on the itinerary and the `verification` block on the trip. The HTTP API therefore returns `claims: []`.

---

## The model router

There are two language-model calls in a trip (intake and the itinerary) and one classifier call (the request screen).
The router (`agentflow/llm/`) sends each call to the first model in the tier's chain and **fails over** to the next one
when a model is failing or rate limited:

| Tier | Used for | Chain |
|---|---|---|
| strong | arranging the itinerary | `gpt-oss-120b`, `gpt-oss-20b`, `qwen3.8-27b` |
| fast | reading the trip request | `gpt-oss-20b`, `qwen3.8-27b`, `gpt-oss-120b` |
| guard | the request screen | `llama-prompt-guard-2-86m`, then `-22m` |

Groq's limits are per model, so failing over buys headroom. The router keeps its bookkeeping (which model is failing,
how much rate-limit headroom each has) **in memory** and skips a model that cannot take the call. On a 429 it does not
wait on `retry-after`: it counts the failure against that model and moves straight to the next one. If every model
fails, `AllModelsUnavailableError` is raised (HTTP 503 where it reaches a route) and the executor's own
retry-with-backoff does the waiting. There is deliberately no retry pass after the chain is exhausted: two nested
retry layers multiply worst-case latency. Nothing about a call (model, tokens, latency) is stored or shown.

---

## Live progress

SSE, not WebSockets: progress is one-directional. The browser consumes it with `fetch` and a stream reader rather than
`EventSource`, because `EventSource` cannot set an `Authorization` header and the access token is deliberately never in
a cookie. `GET /api/workflows/{id}/stream` does one of three things, decided by the trip's stored state:

* **A finished trip:** the events are **synthesised** from `planning.steps` (`workflow_started`, `plan_ready`, then a
  `task_started` and a `task_completed` or `task_failed` for each step that ran, then `workflow_finished`, in time
  order) and the stream closes. Nothing was stored for this; the compact step record is enough.
* **A running or queued trip:** the bus subscription is registered **before** the buffered events are replayed, so an
  event published during the replay is queued, not lost; then live events follow until `workflow_finished`.
* **A run that finished while the stream was attaching:** the keep-alive tick (every 15 s, a `: keepalive` comment)
  re-reads the stored state, and if the run is over it sends a closing `workflow_finished` instead of idling forever.

The bus is in memory and in one process by design. Its queues are bounded and `publish` never awaits, so a browser that
stopped reading drops events instead of slowing the run. It keeps a bounded history per trip (up to 500 events, kept
for five minutes after the trip ends, for at most 200 trips) so that a browser that reconnects mid-run catches up.
Closing the tab cannot abort a run; a disconnect closes only the subscription. A second worker would need Redis here,
and that limit is documented rather than discovered.

---

## Security

**Passwords:** argon2id, library defaults unmodified; at least 8 characters, and not in a short list of common
passwords.

**Access tokens:** JWT, 15 minutes, carrying the session id (`sid`), held in a JavaScript variable and never in
`localStorage` or a readable cookie. The server honours a token only while its session is live, so a revoked device
stops working on its next request, and so does a suspended account.

**Sessions: one record per device.** Every sign-in creates one `sessions` document with the device's browser, system and
address, and an **absolute expiry** (`REFRESH_TOKEN_DAYS` from the sign-in; rotating never extends it). The cookie's
lifetime is what remains of it. "My devices" lists the live sessions, shows ids and metadata and **never a token or a
hash**, and lets a person sign out one device or all the others.

**Refresh tokens:** opaque random strings, stored only as SHA-256 hashes (the current one, and up to five superseded
ones), in an httpOnly cookie scoped to `/api/auth`.

* **Atomic rotation.** One `find_one_and_update` matches the session whose *current* hash is the one presented, and is
  not revoked or expired; it swaps in the new hash and pushes the old one onto `previous_token_hashes`. The filter *is*
  the check, which is what makes it correct without a transaction (a standalone MongoDB has none).
* **Reuse detection.** A presented token that matches no current hash but appears among the previous ones was already
  spent, so it was stolen or replayed. The session is **revoked** (`reuse_detected`), `token_reuse_detected` is audited,
  and the caller gets a 401. Two simultaneous refreshes with one cookie yield exactly one winner; the loser is treated as
  a replay. That is why the frontend shares a single in-flight refresh.
* **Password change** revokes every other session.

**Login throttling:** five failures per (email, IP) in fifteen minutes locks that pair out. Scoped per IP so an attacker
cannot lock a real user out from elsewhere. The lockout is checked before the password is verified, so a correct guess
against a locked pair reveals nothing. Every outcome is audited.

**Authorization:** reads filter on `{_id, user_id}` together, so another user's trip is a 404, not a 403 (a 403 would
confirm the id exists). The itinerary and the bookings are looked up by owner too. Analytics begin with a `$match` on the
caller's id, so there is no code path that could total another traveller's trips.

**Secrets:** provider keys come from `.env` via settings and are never logged or returned. `/health/ready` reports only
booleans (configured or not), never a value. The provider HTTP layer scrubs credentials from the URLs and messages it
logs.

**Provider content** is untrusted by construction: fenced, labelled, forged fences neutralised, and heuristically
quarantined when it reads as instructions. Venue names from OpenStreetMap are treated this way before they reach the
itinerary prompt. Chunk-scanning every venue with the classifier is deliberately *not* done: it would spend the daily
request cap on every trip.

---

## Data model

Standalone MongoDB: **no multi-document transactions, no change streams.** Every state change is a single-document
atomic operation, and the in-process event bus replaces change streams. `python -m scripts.init_db` creates every
collection with its validator and its named indexes (idempotent). The full specification is
[DATABASE.md](DATABASE.md); the structure itself is code, in `agentflow/db/schema/`.

| Collection | Holds |
|---|---|
| `users` | accounts, travel profile and preferences, trip counters; unique `email` |
| `sessions` | one record per signed-in device: current and previous token hashes, device, absolute expiry, revocation; unique `token_hash`; expires at `expires_at` |
| `login_attempts` | failed-sign-in counters per email and IP; unique `key`; expires on its own |
| `audit_log` | security and booking events; entries expire after 400 days |
| `destinations` | 45 curated cities: airports, coordinates, aliases, tags |
| `provider_cache` | cached provider responses; unique `key`; expires at `expires_at` |
| `trips` | the trip: request, status, headline numbers, booking summary, `planning.steps[8]`, verification |
| `itineraries` | the plan, one per trip: options considered, choices, budget, days, sources, the written answer; unique `trip_id` |
| `bookings` | flight and hotel reservations with their `attempts`; **unique `(trip_id, kind)`** |

Three indexes carry correctness rather than speed on the core path. `users_email_unique` is how duplicate registration is
detected (a read-then-write check would lose the race). `itineraries_trip_unique` allows one plan per trip.
`bookings_trip_kind_unique` is what makes booking idempotent. The unique `sessions.token_hash` plus the atomic rotation
make a refresh token belong to exactly one session.

---

## Testing

Three suites: backend (pytest, real MongoDB in the three `<MONGODB_PREFIX>_test_*` databases), frontend (Vitest, Testing Library, MSW)
and end to end (Playwright). The default suites make **no network calls**: Groq and every travel provider are replaced
by fakes and recorded fixtures (`tests/fakes/`, `tests/fixtures/`), so they are fast, deterministic, and spend none of
any free-tier quota (SerpApi allows 250 searches a month; a test run must never touch that).

Besides ordinary unit and integration tests, the backend has tests that pin the structure: each of the eleven collection
specs is created in a real database, in the right one of the three, and checked (validator, indexes), the read layer is checked against the sample
payloads, the fixed plan in `views.py` is checked against `plan.py`, and one test scans everything the pipeline stores or
emits for engine vocabulary.

That has a known blind spot, worth stating: a fake replaces the code under test, so it cannot catch a change in how the
real client behaves. `scripts/live_contract_check.py` (Groq) and `scripts/travel_contract_check.py` (one cheap call per
travel provider) exist for exactly that, and are run by hand.

The end-to-end suite runs the real application, orchestrator and MongoDB (`<prefix>_e2e_users|travel|planner`, dropped and rebuilt on every
start, and dropped for good after the run by `scripts/e2e_cleanup.py`) in a browser, faking only the outside world. `scripts/e2e_server.py` overwrites every provider key with a fake and
points provider base URLs at a closed port, so even a path that bypassed the fakes could not reach a real API.

---

## Deliberate limits

Stated so the next maintainer finds them here rather than by surprise.

**Bookings are sandbox records.** They prove the flow, not a purchase. Sandbox fares differ from the Google Flights
prices the plan used, and placeholder passenger details are used. Going live needs a passenger-details step that does not
exist.

**Execution state is in-process.** A run suspended awaiting approval is a coroutine parked on a future, not a
checkpointed state machine. A restart loses in-flight runs and the live event history; on startup anything still queued
or running becomes `interrupted`, and a finished trip's timeline is rebuilt from its stored steps. If a restart happens
between a booking claim and its result, the leg stays `pending` and is not booked again automatically (see
idempotency).

**Single process.** The event bus, the approval registry and the model router's bookkeeping all live in memory. A second
worker would need Redis for all three.

**One trip at a time.** There is no admission queue. Concurrent runs would drain the SerpApi quota and Groq's limits.

**Free-tier quotas are the real ceiling.** SerpApi 250 searches a month (cached, but new routes still cost one each),
Groq's daily request cap and per-minute tokens.

**An itinerary is a snapshot.** `itineraries.options` keeps the prices seen at planning time and never refreshes them.

**Localhost.** Cookie and CORS policy is configuration-driven, but TLS, tunnelling and `SameSite=None` are out of scope.

**No email.** No verification mail and no password reset; the admin API can change a user's role, name and active state
but not their password. Strict email validation also refuses reserved domains like `.local`, which once caused demo
accounts that existed in the database but could never log in.

**Scope of a trip.** Up to 9 travellers and 21 nights, one currency, no multi-city, no cancellation or amendment, no
seat or baggage selection.
