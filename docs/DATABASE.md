# TripPilot database: three databases for who, what and how

TripPilot keeps its data in **three MongoDB databases**, named from one prefix (`MONGODB_PREFIX`, default `tp`):

| Database | Question it answers | Collections |
|---|---|---|
| `tp_users` | **Who** is using the app, and how are they signed in? | `users`, `sessions`, `login_attempts`, `audit_log` |
| `tp_travel` | **What** was asked, planned and booked? | `destinations`, `provider_cache`, `trips`, `itineraries`, `bookings` |
| `tp_planner` | **How** was each plan made? | `runs`, `run_steps` |

Eleven collections in total, every one of them about travel, about keeping travellers safe, or about how a plan was produced.
Local standalone MongoDB (`mongodb://localhost:27017`, no authentication in development, no transactions: every write is one
atomic update of one document).

**The prefix.** `MONGODB_PREFIX=tp` gives `tp_users`, `tp_travel`, `tp_planner`. The old name `MONGODB_DB` is still read as the same
setting (`MONGODB_PREFIX` wins if both are set). The test suite uses `<prefix>_test_users|travel|planner`, the end-to-end suite
`<prefix>_e2e_users|travel|planner`, so a test can never touch your data.

**Every document** carries `schema_version: 2`. Ids that cross collections are **hex strings** of the other document's `_id`
(`user_id`, `trip_id`, `run_id`, `session_id`); a collection's own `_id` is an ObjectId.

**In the code** one object, `TripPilotDB` (`agentflow/db/client.py`, returned by `get_db()`), hides the split: `db.users`, `db["sessions"]`,
`db.trips`, `db.runs` all work, and each name is routed to the right database by the `database` field of its collection spec
(`agentflow/db/schema/*.py`). A name that is not a declared collection is an error, never a stray collection.

---

## 1. What is deliberately NOT stored

No model names, token counts, prompts, per-call latencies, notional cost, circuit-breaker state, raw search dumps, per-step claims,
tool-call logs or event streams, **anywhere**, including the planner database. `tp_planner` records *what happened* (which steps
ran, in what order, how long each took, how it ended), never *what the language model was asked or answered*. The live event stream
lives in memory only. The engine may write log files; it never writes to the database. A test scans every stored document for this
vocabulary, and another checks the field names of the planner collections.

Also not stored: date of birth, passport numbers and other sensitive passenger details (a future, encrypted step), and raw
refresh tokens (only their SHA-256).

---

## 2. How the three databases relate

```
tp_users                       tp_travel                                    tp_planner
--------                       ---------                                    ----------
users 1 ──< sessions           trips 1 ── 1 itineraries                      runs 1 ──< run_steps
users 1 ──< audit_log          trips 1 ──< bookings (one flight, one hotel)  (one run per planning, 8 steps each)
login_attempts (standalone)    destinations, provider_cache (standalone)

   trips.user_id ──────────► users._id (hex)
   trips.latest_run_id ────► runs._id  (hex)         runs.trip_id ──► trips._id (hex)
   trips.planning_state is a copy of that run's state (so "my trips still planning" is one query)
```

Databases never reference each other with anything but these hex ids, so each can be backed up, inspected or dropped on its own.

---

## 3. `tp_users`: who

### `users`: accounts, profile, preferences
Written by: sign-up (`auth/service.py`), profile edits, admin changes, and the trips repository (the `stats` counters).

```json
{ "schema_version": 2, "email": "demo@trippilot.app", "name": "Demo User", "password_hash": "$argon2id$...",
  "role": "user", "status": "active",
  "profile": { "home": { "city": "Delhi", "iata": "DEL", "country_code": "IN" }, "phone": null },
  "preferences": { "currency": "INR", "interests": ["Beaches", "Food"], "default_travellers": 2, "default_budget": null },
  "stats": { "trips": 3, "bookings": 2, "last_trip_at": "2026-11-15T09:00:00Z" },
  "last_login_at": "...", "created_at": "...", "updated_at": "..." }
```
`email` is lowercased and unique; `role` is `user | admin`; `status` is `active | suspended` (the API shows `is_active`). `stats` are
denormalised counters so "N trips" needs no count query. Indexes: `users_email_unique`, `users_role`, `users_created`.

### `sessions`: one record per signed-in device
Written by: login, refresh, logout, password change, admin suspension.

```json
{ "schema_version": 2, "user_id": "hex", "token_hash": "sha256 of the CURRENT refresh token",
  "previous_token_hashes": ["sha256", "... at most 5, newest last"],
  "device": { "user_agent": "Mozilla/5.0 ...", "browser": "Chrome 140", "os": "Windows 11", "ip": "127.0.0.1" },
  "created_at": "...", "last_seen_at": "...", "rotated_at": "...", "expires_at": "...", "revoked_at": null, "revoked_reason": null }
```
Refresh rotation is one atomic `find_one_and_update`; presenting a *previous* token revokes the session (`reuse_detected`).
`revoked_reason`: `logout | reuse_detected | password_changed | admin | user_revoked`. A TTL index removes the record at `expires_at`.
Indexes: `sessions_token_hash` (unique), `sessions_prev_hashes`, `sessions_user_active`, `sessions_expiry_ttl`.
**Not stored:** any raw token.

### `login_attempts`: brute-force throttle
Written by: failed sign-ins. `{ "key": "email|ip", "count": 3, "first_at": "...", "expires_at": "..." }`. Five failures per key in
15 minutes lock that pair out (per IP, so an attacker cannot lock a real user out). Unique on `key`; TTL on `expires_at`, so the
counter simply disappears.

### `audit_log`: security and booking trail
Written by: `record_audit` (never raises). `{ "event": "booking_confirmed", "user_id": "hex?", "session_id": "hex?", "trip_id": "hex?",
"ip": "...", "detail": "flight YK2QYW", "created_at": "..." }`. Events are travel and security only: `register`, `login_success`,
`login_failed`, `login_locked`, `logout`, `session_revoked`, `token_reuse_detected`, `password_changed`, `profile_updated`,
`trip_requested`, `trip_blocked`, `selection_changed`, `booking_requested`, `booking_confirmed`, `booking_failed`, `booking_refused`,
`booking_denied`, `content_quarantined`, `admin_user_updated`. Kept 400 days (TTL on `created_at`).

---

## 4. `tp_travel`: what

### `destinations`: curated reference data
Written by: `scripts/seed_destinations.py` (seeded by `init_db`), read by the trip form and by intake.

```json
{ "schema_version": 2, "slug": "goa", "name": "Goa", "aliases": ["Panaji", "Panjim"],
  "country": { "name": "India", "code": "IN" }, "region": "Goa",
  "airports": [{ "iata": "GOI", "name": "Dabolim Airport", "distance_km": 13 }],
  "location": { "type": "Point", "coordinates": [73.8262, 15.4957] }, "timezone": "Asia/Kolkata",
  "tags": ["beach", "food"], "popular_rank": 1, "source": "curated" }
```
45 cities, with coordinates and airport codes verified against Open-Meteo and Duffel when seeded. Unique `slug`, `2dsphere` on
`location`, text index on name and aliases.

### `provider_cache`: cached third-party responses
Written by: the travel providers (SerpApi, Duffel, LiteAPI, Geoapify, Open-Meteo). `{ "key": "serpapi:DEL-GOI:2026-12-20",
"provider": "serpapi", "payload": {...}, "created_at": "...", "expires_at": "..." }`. TTL on `expires_at` (flight searches 12 h, to
protect the SerpApi quota of 250 a month). Unique on `key`.

### `trips`: the trip, as the traveller sees it
Written by: the trips repository (create, request fields, headline, booking summary, verification, final state).

```json
{ "schema_version": 2, "user_id": "hex", "title": "Delhi → Goa", "status": "booked",
  "request": { "source_text": "Plan a trip from Delhi to Goa ...", "origin": {"city": "Delhi", "iata": "DEL"},
               "destination": {"city": "Goa", "iata": "GOI"}, "depart_date": "2026-12-20", "return_date": "2026-12-24",
               "nights": 4, "travellers": 2, "budget": {"amount": 60000, "currency": "INR"}, "interests": ["Beaches"], "style": "balanced" },
  "travellers": [{ "role": "lead", "given_name": "Demo", "family_name": "User", "is_placeholder": false }],
  "headline": { "flight": {"airline": "IndiGo", "total": 39604}, "hotel": {"name": "Baga Beachway", "total": 7164.83}, "spent": 46768.83, "remaining": 13231.17, "within_budget": true },
  "booking": { "status": "booked", "sandbox": true, "flight_booking_id": "hex", "hotel_booking_id": "hex", "notes": [] },
  "verification": { "passed": true, "checks": [...], "issues": [], "review": "Checked by code ..." },
  "latest_run_id": "hex", "planning_state": "completed",
  "warnings": [], "rerun_of": null, "created_at": "...", "updated_at": "..." }
```
* `status` is the trip's life: `planning | planned | booked | partially_booked | failed | cancelled | interrupted`.
* `booking.status`: `pending | booking | booked | partial | skipped | failed`. `pending` is review before booking (the default): the
  plan is shown and nothing is booked until the traveller presses Book, which flips `pending` to `booking` in one atomic update (the
  guard against a double click) and then to the real outcome.
* `latest_run_id` and `planning_state` are the **only two traces** of how the trip was planned. The rest is in `tp_planner`.
* Indexes: `trips_user_recent`, `trips_user_status`, `trips_user_planning_state` (history filter), `trips_active` (partial, only trips
  whose run is queued or running: the startup sweep), `trips_rerun_of` (sparse).
**Not stored:** how planning went (states, step timings), tokens, models, claims.

### `itineraries`: the plan (one per trip)
Written by: the recorder, and the traveller's "change flight/hotel" action. Holds the day-by-day plan, the budget, the chosen
`selection`, the `options` considered (a snapshot with the prices seen at planning time), `sources` (`{n, title, url}`) and
`summary_markdown`, the written answer. Unique on `trip_id`. A re-plan creates a **new trip** (`rerun_of`), so there is no revision history.

### `bookings`: flight and hotel reservations
Written by: the booking agent, and the booking the traveller starts with Book. One collection with `kind: flight | hotel`.

```json
{ "schema_version": 2, "trip_id": "hex", "user_id": "hex", "kind": "flight", "provider": "duffel", "status": "confirmed",
  "sandbox": true, "reference": { "code": "YK2QYW", "provider_order_id": "ord_..." },
  "price": { "amount": 261.7, "currency": "EUR" }, "travellers": [{ "given_name": "Demo", "is_placeholder": true }],
  "flight": { "slices": [...] }, "hotel": null,
  "attempts": [{ "at": "...", "offer_id": "off_...", "outcome": "ok", "message": null }],
  "booked_at": "...", "cancelled_at": null, "created_at": "...", "updated_at": "..." }
```
Unique `(trip_id, kind)` is the double-booking guard: a `pending` claim is inserted before the provider is called, so a retry cannot
book twice. `attempts` (each offer tried and its outcome) is travel information, not a tool-call log. Bookings are **sandbox only**
by default and flagged `sandbox: true`.

---

## 5. `tp_planner`: how each plan was made

### `runs`: one document per planning run
Written by: the runs repository (`agentflow/db/repositories/runs.py`), driven by the trip recorder. A trip's first plan is run 1.

```json
{ "schema_version": 2, "trip_id": "hex", "user_id": "hex", "number": 1,
  "request": "Plan a trip from Delhi to Goa, departing 2026-12-20 ...",
  "state": "completed", "started_at": "...", "finished_at": "...", "duration_ms": 41250,
  "steps_summary": { "total": 8, "pending": 0, "running": 0, "retrying": 0, "done": 7, "failed": 0, "skipped": 1 },
  "warning_count": 2, "error": null, "created_at": "...", "updated_at": "..." }
```
`state` is `queued | running | completed | completed_with_warnings | completed_with_errors | failed | cancelled | interrupted`
(`completed_with_errors` = an optional step failed; `completed_with_warnings` = verification found something).
`steps_summary` is a counter recomputed from the steps after each change. Indexes: `runs_trip_number` (unique), `runs_user_state`,
`runs_active` (partial: only queued or running runs, for the startup sweep).

### `run_steps`: one document per step of a run
Written by: the same repository, as each step starts, retries and finishes.

```json
{ "schema_version": 2, "run_id": "hex", "trip_id": "hex", "user_id": "hex",
  "key": "flights", "order": 2, "label": "Search flights DEL → GOI", "status": "done", "attempts": 2,
  "started_at": "...", "finished_at": "...", "duration_ms": 6100, "note": "5 options found",
  "warnings": ["One provider did not answer"], "error": null }
```
`key` is one of `understand | flights | hotels | places | itinerary | booking | verification | answer` (`order` 1 to 8);
`status` is `pending | running | retrying | done | failed | skipped`. **`run_steps` is the single source of truth for steps**; `runs`
holds the run as a whole. Each step is its own document, so the three searches that finish together never overwrite each other.
Unique `(run_id, key)`; `(run_id, order)` and `(trip_id, run_id, order)` for reading a run in order.
**Not stored:** prompts, model names, tokens, claims, tool logs. A failed step keeps a short `note` and `error` only.

---

## 6. How a trip is planned and recorded

1. **Create.** `create_trip` writes the planner side first (a `queued` run and its eight `pending` steps), then the trip with
   `latest_run_id` and `planning_state: queued`. If the trip cannot be written the run is removed again.
2. **Run.** As each step starts, retries and finishes, the recorder updates that step's `run_steps` document. The trip's headline,
   booking summary and verification are written to the trip as their steps finish.
3. **Finish.** The run gets its final state, timings, `warning_count` and `steps_summary` (steps that never ran become `skipped`); then
   the trip gets `planning_state` and `status`. **The rule is always: planner first, then trip**, so a crash between the two leaves a
   trip behind its run, never the other way round. The one exception is the Book claim, whose atomic update of the trip is the guard
   against double booking and must come first.
4. **Restart.** Execution state is in memory, so at startup every run still `queued` or `running` is ended as `interrupted` (steps
   left running become `failed`, pending ones `skipped`), and every trip that still says its planning is active is brought in line with
   its run. Bookings left `pending` are left alone on purpose: the provider may already have booked.
5. **Read.** The API assembles the old `planning` block (state, timings, eight steps) in memory from the two planner collections, so
   `agentflow/api/views.py` and the HTTP responses are exactly as before. A trip list asks for the run only, not the steps.

The HTTP API keeps its shapes (`/api/workflows`, tasks, SSE; see `docs/TRAVEL_CONTRACT.md`): workflow `status` is the run state
(`queued` is exposed as `pending`); each step key maps to a legacy task (`understand` 1, `flights` 2, `hotels` 3, `places` 4,
`itinerary` 5, `booking` 6, `verification` 7, `answer` 8). `totals` is `{}` and `claims` is `[]` because tokens and claims are not
recorded. Changing the flight or hotel (`/select`) leaves the steps alone; `/book` flips only the booking step.

**Analytics** (`GET /api/analytics/summary`) counts trips by status, budget and spend per currency, top destinations, routes and
interests, trips per day, and the average planning time (from `runs.duration_ms`). **Admin health** adds a per-database report with
document counts, and `/health/ready` says whether every database has every collection.

---

## 7. Setting it up, moving data, cleaning up

| Task | Command |
|---|---|
| Create or verify the three databases (idempotent; seeds demo accounts and destinations) | `python -m scripts.init_db` |
| Same for the test databases, or a named prefix | `python -m scripts.init_db --test-db` / `--prefix NAME` |
| Rebuild from scratch (drops exactly the three, asks first) | `python -m scripts.init_db --drop` |
| Move the old single database `travel_planner` into the three | `python -m scripts.migrate_to_v3 [--dry-run] [--replace]` |
| Drop every database the end-to-end suite left behind | `python -m scripts.e2e_cleanup [--dry-run]` |

`migrate_to_v3` copies every document keeping its `_id` (idempotent), splits each old `trips.planning` block into one run and its
steps, prints source and target counts per collection and fails on any mismatch. It never changes or drops the source database.
`--replace` empties the target collections first (needed because `init_db` seeds demo users whose ids differ from the old ones).
A database older than schema version 2 is first converted with `python -m scripts.migrate_to_v2 --apply`.

**Tests.** The schema is built once per pytest session in `<prefix>_test_users|travel|planner`; each test only empties the
collections (a few milliseconds), and all three databases are dropped before and after the session, also when tests fail. Give a
second engineer's run its own prefix (`$env:MONGODB_PREFIX='tp_other'`); two runs on one prefix break each other.

---

## 8. Working on this database

* Add or change a collection by editing its `SPEC` in `agentflow/db/schema/` (it names its database: `users`, `travel` or
  `planner`) and running `python -m scripts.init_db` (idempotent: it updates validators and indexes). Bump `schema_version` and
  write a migration if a change is not additive.
* Validators run in `moderate` mode with action `error`: a malformed write is refused, older documents are left alone. They check
  the top level (required fields, types, enums); nested provider payloads stay flexible on purpose.
* Keep `api/views.py` and `docs/TRAVEL_CONTRACT.md` in step: the frontend reads that contract.
* Never store tokens, model names, prompts or step-by-step engine records (section 1).

---

## 9. What the research said (web search, 2026)

| Finding | Design decision |
|---|---|
| Travel platforms model flights and hotels as **one polymorphic `bookings` collection with a type field** ([OneUptime](https://oneuptime.com/blog/post/2026-03-31-mongodb-design-travel-booking-schema/markdown)) | one `bookings` collection, `kind: flight\|hotel` |
| Design around **what is read and written together**: embed what is read together, reference what changes independently ([MongoDB manual](https://mongodb.com/docs/manual/data-modeling/concepts/embedding-vs-references/)) | the trip list reads a small `trips` document; the heavy plan is `itineraries`; each step is its own `run_steps` document because steps change independently |
| **schema.org `Reservation`** is the standard vocabulary: status, who, total price, booking time ([schema.org](https://attic.schema.org/Reservation)) | booking fields: `status`, `travellers`, `price`, `booked_at` |
| **Duffel's order** carries passengers, slices of segments, a booking reference ([Duffel](https://duffel.com/docs/api/v2/orders/create-order)) | booking keeps `slices`, a provider reference, `status`, `cancelled_at` |
| **TripIt's model is a Trip containing typed plan objects** ([TripIt](https://www.rubydoc.info/gems/tripit/TripIt/Trip)) | `trips` is the container; the itinerary holds typed day items |
| **Sessions**: one record per session, rotation must be atomic, a reused rotated token revokes the session, short access tokens and an absolute lifetime ([session management](https://guptadeepak.com/ciam-compass/best-practices/session-management/)) | `sessions` as described in section 3 |
| **`schema_version`** lets old and new shapes coexist during a migration ([MongoDB patterns](https://sparshneel.substack.com/p/mongodb-schema-design-patterns-a)) | every document has `schema_version: 2` |
| Separating **who / what / how** into databases lets each have its own lifecycle (drop the planner history without touching accounts or trips) | the three-database split |
