# Setting up TripPilot

Written for someone setting this up for the first time on Windows. Where a step can go wrong, the symptom and the fix
are given.

Linux and macOS work too; only the virtualenv path, the MongoDB install and the `start.ps1` / `stop.ps1` convenience
scripts are Windows-specific.

The fast route is [Section 6](#6-one-command-run-startps1): once the prerequisites are in place,
`.\scripts\start.ps1` does the rest.

---

## 1. What you need first

| | Version used | Notes |
|---|---|---|
| Python | **3.14.7** | Every pinned dependency ships a wheel for 3.14, so nothing is built from source. Older versions may work, but only 3.14 is what the pins were verified on. |
| Node.js | 24.x | 20+ is fine. |
| MongoDB Community Server | 9.0.x | Standalone. A replica set is **not** needed. |
| MongoDB Compass (optional) | any recent | To look at the data. [Section 3](#3-the-database). |
| Groq API key | n/a | **Required.** Free at <https://console.groq.com/keys>. |
| Travel provider keys | n/a | All optional: SerpApi, Duffel, LiteAPI, Geoapify. What each is for, and what degrades without it: [API_KEYS.md](API_KEYS.md). |

### Installing MongoDB on Windows

```powershell
winget install --exact --id MongoDB.Server --accept-package-agreements
```

Approve the Windows elevation prompt. From a non-interactive shell the prompt cannot be answered and the installer
fails with exit code 1602, so run it from a normal terminal. (Or use the MSI from
<https://www.mongodb.com/try/download/community> and choose "Install MongoDB as a Service".)

This registers a Windows service that starts automatically. Check it:

```powershell
Get-Service MongoDB
Test-NetConnection localhost -Port 27017 -InformationLevel Quiet   # True
```

If you prefer not to install a service, download the MongoDB zip and run `mongod --dbpath <folder>` yourself before
starting the backend.

TripPilot uses its **own three databases**, `tp_users`, `tp_travel` and `tp_planner`, named from one prefix
(`MONGODB_PREFIX`, default `tp`; the older `MONGODB_DB` is read as the same setting). It never touches other databases on
the server. MongoDB creates each when its first collection is written; `scripts\init_db.py` (below) does that explicitly.

---

## 2. Backend

```powershell
cd D:\Autonomous-Travel-Planner
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If pip starts compiling anything, you are on an older Python than the pins expect: check `python --version`. (The
scripts below call `.\.venv\Scripts\python.exe` directly, so activating the virtualenv is optional.)

### Configuration

```powershell
Copy-Item .env.example .env
```

Then edit `.env`. Two values are required:

```ini
GROQ_API_KEY=gsk_...            # the app refuses to start without it
JWT_SECRET=...                  # at least 32 characters
```

Generate the secret:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Everything else has a working default. The settings the application reads (`agentflow/config.py`):

| Variable | Default | Meaning |
|---|---|---|
| `APP_NAME`, `ENVIRONMENT`, `LOG_LEVEL` | TripPilot, development, INFO | |
| `GROQ_API_KEY` | none, **required** | the two language-model calls and the request screen |
| `MONGODB_URL`, `MONGODB_PREFIX` | `mongodb://localhost:27017`, `tp` | the server, and the prefix of the three databases (`tp_users`, `tp_travel`, `tp_planner`) |
| `JWT_SECRET` | none, **required**, 32+ characters | signs access tokens |
| `ACCESS_TOKEN_MINUTES` | 15 | access token lifetime |
| `REFRESH_TOKEN_DAYS` | 7 | the absolute lifetime of one sign-in (one device); after it the person signs in again, however often the refresh token was rotated |
| `COOKIE_SECURE`, `COOKIE_SAMESITE` | false, lax | `false` is correct for `http://localhost`; `true` only when served over HTTPS |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | allowed browser origins, comma-separated |
| `MAX_PARALLEL_TASKS` | 3 | executor concurrency (1 to 8) |
| `APPROVAL_TIMEOUT_SECONDS` | 300 | how long a booking approval waits before it is denied |
| `REVIEW_BEFORE_BOOKING` | true | planning never books: the plan is shown first, the traveller can change the flight or hotel, then presses Book. `false` gives the old behaviour (`AUTO_BOOK` decides) |
| `AUTO_BOOK` | true | only with `REVIEW_BEFORE_BOOKING=false`: book straight after planning when the plan is within budget; `false` asks for approval in the UI first |
| `TRAVEL_SANDBOX_ONLY` | true | refuse to book unless both booking keys are sandbox keys. Leave it on |
| `SERPAPI_API_KEY` | empty | real Google Flights prices |
| `DUFFEL_API_TOKEN`, `DUFFEL_BASE_URL` | empty, `https://api.duffel.com` | flight booking (test tokens start `duffel_test_`) |
| `LITEAPI_API_KEY`, `LITEAPI_BASE_URL` | empty, `https://api.liteapi.travel/v3.0` | hotels (sandbox keys start `sand_`) |
| `GEOAPIFY_API_KEY` | empty | restaurants and sights |
| `PROVIDER_CACHE_TTL_MINUTES` | 720 | how long provider responses are cached in MongoDB (protects SerpApi's 250 searches a month) |

The travel provider keys are optional: a missing one skips that provider with a warning in the run. See
[API_KEYS.md](API_KEYS.md) for how to get each. `.env` is gitignored: never commit it. Variables the application does
not read are ignored.

Notes on a few settings:

- `TRAVEL_SANDBOX_ONLY=true` (default) makes the booking agent refuse to book unless both booking keys are sandbox or
  test keys. Leave it on.
- `COOKIE_SECURE=false` is correct for `http://localhost`. Set it to `true` only when serving over HTTPS, or the refresh
  cookie is dropped and you are signed out on every reload.

---

## 3. The database

### Create it

```powershell
.\.venv\Scripts\python.exe -m scripts.init_db
```

Idempotent: safe to run as often as you like. It pings MongoDB, creates **eleven collections in three databases** with their
validators and named indexes, seeds the demo accounts and the 45 curated destinations, and prints a summary table. It exits non-zero
if anything failed.

```
Server   : mongodb://localhost:27017  (MongoDB 9.0.4)

Database : tp_users  (who: accounts, sign-in sessions, login throttling and the audit trail)
  users                3        3  users_email_unique, users_role, users_created
  sessions             0        4  sessions_token_hash, sessions_prev_hashes, sessions_user_active, sessions_expiry_ttl
  login_attempts       0        2  login_attempts_key, login_attempts_ttl
  audit_log            0        3  audit_event_time, audit_user_time, audit_ttl

Database : tp_travel  (what: destinations, provider cache, trips, itineraries and bookings)
  destinations        45        5  destinations_slug, destinations_aliases, destinations_text, ...
  provider_cache       0        2  provider_cache_key_unique, provider_cache_ttl
  trips                0        5  trips_user_recent, trips_user_status, trips_user_planning_state, trips_active, ...
  itineraries          0        2  itineraries_trip_unique, itineraries_user
  bookings             0        3  bookings_trip_kind_unique, bookings_user_recent, bookings_reference

Database : tp_planner  (how each plan was made: one run per planning attempt, one step per stage)
  runs                 0        3  runs_trip_number, runs_user_state, runs_active
  run_steps            0        3  run_steps_run_key, run_steps_run_order, run_steps_trip

Databases: 3   Collections: 11   Indexes (excl. _id): 35   Users: 3 (3 created this run)   Destinations: 45 ...
```

(Abridged. Document counts are for a first run on an empty database; a second run reports the users as already
existing.)

Flags:

| Flag | Effect |
|---|---|
| `--test-db` | bootstrap the test databases `<MONGODB_PREFIX>_test_users|travel|planner` (what the backend tests use); seeds nothing |
| `--prefix NAME` | bootstrap the three databases `NAME_users`, `NAME_travel`, `NAME_planner` instead |
| `--drop` | delete the three databases first and rebuild them (nothing else on the server); asks you to type the prefix (or pass `--yes`) |
| `--yes` | do not ask before `--drop` |
| `--no-seed` | do not create the demo accounts or the destinations |
| `--explain` | also print, for every index, why it exists |
| `--strict` | exit non-zero when one of the collection spec modules is missing (a packaging check, used by CI) |
| `--quiet` | print one summary line (what `start.ps1` uses) |

The demo accounts:

```
admin@trippilot.app    / AgentFlowAdmin2026     (admin)
demo@trippilot.app     / AgentFlowDemo2026
student@trippilot.app  / AgentFlowDemo2026
```

(They keep the `trippilot.app` domain from the engine TripPilot was built on; the domain is deliberately not `.local`,
which the email validator refuses.) An existing account is never touched: its password is not overwritten.

### The old single database (`travel_planner`)

Before the split, everything lived in one database, `travel_planner`. `init_db` never reads or changes it (it only lists it
as a warning while it exists). Move its data into the three new databases once:

```powershell
.\.venv\Scripts\python.exe -m scripts.migrate_to_v3 --dry-run     # report what would be copied; writes nothing
.\.venv\Scripts\python.exe -m scripts.migrate_to_v3 --replace     # copy it (empties the targets first; init_db had seeded demo users)
```

Every document keeps its `_id`; each old trip's embedded `planning` block becomes one `runs` document and its `run_steps`;
source and target counts are printed per collection and any mismatch fails the run. The source is never changed, so you drop
`travel_planner` yourself when you are happy. A database older than schema version 2 (the 13-collection layout) is first
converted in place. That script is a dry run unless you pass `--apply`:

```powershell
.\.venv\Scripts\python.exe -m scripts.migrate_to_v2            # report what would change; writes nothing
.\.venv\Scripts\python.exe -m scripts.migrate_to_v2 --apply    # do it
.\.venv\Scripts\python.exe -m scripts.migrate_to_v2 --db NAME  # a database other than travel_planner
```

What it does, in order: converts `users` in place (`is_active` becomes `status`; `profile`, `preferences`, `stats`,
`updated_at` and `schema_version: 2` are added; nothing is lost); drops the old `bookings` (sandbox test data from the
old layout; the bookings exist only in the providers' sandboxes); drops the engine-shaped collections (workflows,
tasks, events, model calls, raw research, search cache, tool invocations, refresh tokens); drops indexes the new schema
does not declare from the collections it keeps; and creates the nine collections with their validators and indexes.
`audit_log`, `provider_cache` and `login_attempts` stay as they are. **Old trips are not migrated** (they were test runs)
and **everyone signs in again once**, because sessions are new. It is idempotent: running it again reports "nothing to do".

### Looking at it in MongoDB Compass

1. Open Compass and connect to `mongodb://localhost:27017`.
2. Open the databases `tp_users`, `tp_travel` and `tp_planner`. Their eleven collections are listed.
3. In a collection, the **Indexes** tab shows its indexes (look for `bookings_trip_kind_unique`) and the **Validation**
   tab shows its rules.
4. `tp_travel.trips` is the most interesting: open a document to see the request, the headline price and the booking summary.
   Its eight planning steps are in `tp_planner.run_steps` (filter by that trip's `trip_id`).

Compass only reads here; nothing in TripPilot depends on it.

### Optional: sample trips

```powershell
.\.venv\Scripts\python.exe -m scripts.seed --with-runs
```

Plans two sample trips (Delhi to Goa, Mumbai to Jaipur) through the real pipeline so the dashboard and Insights have
history. The model and the six providers are replaced by the test fakes for that run, so it **spends no quota** and the
prices in those two trips are canned, not live. It does nothing if the demo account already has trips; plain
`python -m scripts.seed` only creates the accounts.

To refresh or re-verify the destinations on their own: `python -m scripts.seed_destinations` (upsert) and
`python -m scripts.seed_destinations --verify` (re-checks the data against Open-Meteo and Duffel; makes network calls,
writes nothing).

---

## 4. Run the backend

```powershell
.\.venv\Scripts\python.exe -m uvicorn agentflow.api.main:app --reload
```

On startup the application also creates or updates the collections, validators and indexes (`ensure_schema`), and marks
any trip left `queued` or `running` by a previous process as `interrupted`.

Check it:

```powershell
curl http://127.0.0.1:8000/health/ready
```

```json
{"status":"ready","mongodb":true,"groq_configured":true,
 "providers":{"groq":true,"serpapi":true,"duffel":true,"liteapi":true,"geoapify":true},
 "sandbox_only":true,"auto_book":true,"review_before_booking":true,"booking_available":true}
```

Every provider entry is a boolean ("is a key configured"); no key value is ever returned. `mongodb: false` means MongoDB
is not running. `booking_available` is true only when both booking keys are present and, with `TRAVEL_SANDBOX_ONLY`
on, are sandbox keys. Interactive API docs: <http://127.0.0.1:8000/docs>.

---

## 5. Frontend

In a second terminal:

```powershell
cd D:\Autonomous-Travel-Planner\frontend
npm install
npm run dev
```

Open <http://localhost:5173> (or <http://127.0.0.1:5173>) and sign in. Other scripts: `npm run build` (typecheck, then a
production build), `npm test` (unit tests), `npm run test:e2e` (browser tests).

The dev server proxies `/api` and `/health` to `http://127.0.0.1:8000`, so the browser sees one origin: no CORS
preflight, and the refresh cookie is an ordinary same-origin cookie. Point it elsewhere with `VITE_API_TARGET`. Two
optional build-time variables replace the map's tiles (OpenStreetMap by default): `VITE_MAP_TILES_DARK` and
`VITE_MAP_TILES_LIGHT`, each a tile URL template such as `https://tiles.example.com/{z}/{x}/{y}.png`. The developer
guide is [FRONTEND.md](FRONTEND.md).

**If a styling change does not show up,** restart the dev server. A Vite dev server that started before
`tailwind.config.js` changed can keep serving CSS generated from the old config.

---

## 6. One-command run (`start.ps1`)

```powershell
.\scripts\start.ps1
```

It:

1. checks the MongoDB service is running, and if not prints the exact elevated command to start it
   (`Start-Process powershell -Verb RunAs ...`);
2. checks `.venv`, `.env` (GROQ_API_KEY and JWT_SECRET set) and `frontend\node_modules` (runs `npm ci` the first time);
3. runs `scripts\init_db.py` quietly;
4. starts uvicorn on `127.0.0.1:8000` (with `--reload`) and `npm run dev` on `127.0.0.1:5173` as background processes,
   logging to `logs\api.log` and `logs\web.log` and recording PIDs in `logs\api.pid` and `logs\web.pid`;
5. polls `/health` until the API answers, then prints the URLs and the demo login.

Running it again while TripPilot is up just prints the URLs. Options: `-ApiPort`, `-UiPort`, `-NoUi` (API only),
`-SkipDbInit`, `-StartupTimeoutSeconds`.

```powershell
.\scripts\stop.ps1
```

stops exactly the processes it started (and their children: uvicorn's reloader and worker, Vite under node), then
verifies the ports are free. A process it did not start that happens to hold a port is reported and left alone. MongoDB
is never stopped. `logs\` is gitignored.

The UI is served on `127.0.0.1`. Open the address the script prints; `localhost` can resolve to IPv6 on Windows while the
dev server listens on IPv4.

---

## 7. Tests

```powershell
# Backend: offline, no quota, needs MongoDB running
.\.venv\Scripts\python.exe -m pytest tests -q

# Frontend
cd frontend; npm test

# End to end: a real browser against the real stack, with faked providers
cd frontend; npm run test:e2e
```

Backend tests use three real MongoDB databases, `<MONGODB_PREFIX>_test_users|travel|planner`: the schema is built once per
session, each test only empties the collections, and the three databases are dropped before and after the session. The
end-to-end suite starts `scripts\e2e_server.py`: the actual backend, orchestrator and MongoDB in `<prefix>_e2e_users|travel|planner`
(dropped and rebuilt on every start, and dropped for good by `python -m scripts.e2e_cleanup`, which Playwright runs after the
suite), with Groq and **all travel providers faked** and every provider key overwritten with an obvious fake. Neither
suite touches your `tp_*` data or any provider quota. The first end-to-end run downloads Chromium:

```powershell
cd frontend; npx playwright install chromium
```

### Checking the live APIs

```powershell
.\.venv\Scripts\python.exe -m scripts.live_contract_check                       # Groq
.\.venv\Scripts\python.exe -m scripts.travel_contract_check                     # one cheap call per travel provider
.\.venv\Scripts\python.exe -m scripts.travel_contract_check --include-serpapi   # also 1 SerpApi search (cached)
```

Assertions against the real services (model ids still exist, strict JSON schema still returns the declared shape,
each provider still answers the way the client expects). Run them when something works offline but fails for real. They
spend a handful of requests; `--include-serpapi` spends one of the 250 monthly searches. They never book anything.

---

## 8. When something is wrong

**`ValidationError` on startup, mentioning `groq_api_key` or `jwt_secret`**: `.env` is missing or incomplete. The app
refuses to run half-configured. `start.ps1` checks for this first and says which value is missing.

**`mongodb: false` from `/health/ready`, or `init_db` says it cannot reach MongoDB**: the service is not running.
`Get-Service MongoDB*`, then from an *elevated* PowerShell `Start-Service MongoDB`.

**`init_db` says the database is "still in the previous layout"**: it has data from the 13-collection version. Run
`python -m scripts.migrate_to_v2` (a dry run) and then with `--apply` (section 3).

**`init_db` warns about "collections of the previous layout are still present"**: the old collections are harmless but
unused; `migrate_to_v2 --apply` removes them.

**A trip has no flights (or hotel, or places)**: that provider has no key, or failed. Open the trip: the step shows a
warning that names the reason. Add the key ([API_KEYS.md](API_KEYS.md)); the answer's gaps are stated, never papered
over.

**Nothing is booked, and the plan says "Not booked yet"**: that is review before booking (the default). Look the plan over, change the flight or hotel if you like, then press Book. Set `REVIEW_BEFORE_BOOKING=false` to book during planning instead.

**Booking was skipped**: the booking section says why. Common reasons: the plan was over budget, a booking key is not a
sandbox key (with `TRAVEL_SANDBOX_ONLY=true`), or `AUTO_BOOK=false` and the approval prompt was not answered within
`APPROVAL_TIMEOUT_SECONDS`.

**No flight prices after a few trips**: SerpApi's free plan is 250 searches a month. Responses are cached for
`PROVIDER_CACHE_TTL_MINUTES`, but each new route or date spends one.

**Logged out on every page reload**: `COOKIE_SECURE=true` over plain HTTP. Set it to `false` for localhost.

**Signed out unexpectedly, in two tabs at once**: refresh tokens rotate, and a spent token presented again revokes the
session. Two tabs that refresh in the same instant can collide. Sign in again.

**Runs fail with "every model in the ... chain failed"**: the Groq key is wrong or expired, or the daily cap is hit.
Confirm with `python -m scripts.live_contract_check`.

**A run sits at `running` forever**: it was orphaned by a backend restart. On startup such runs are marked
`interrupted`; restart the backend and re-run it.

**The map shows grey tiles or a watermark**: a custom `VITE_MAP_TILES_*` URL needs an API key. Remove the variables to
fall back to OpenStreetMap's tiles.

**`start.ps1` says a port is in use**: something else holds 8000 or 5173. Stop it, or use
`-ApiPort 8010 -UiPort 5180`.

**`'..' is not recognized` when running the e2e suite**: run it from the `frontend` directory, not the repository root.

---

## 9. Where things live

```
agentflow/            the application
  api/                FastAPI app, routes, dependencies; views.py and queries/ (the read layer)
  agents/             the eight pipeline agents
  auth/               passwords, tokens, sessions, login throttle, profile validation
  travel/             trip models, plan, money rules, builder, guards, cache, destinations.json, providers/
  orchestrator/       DAG executor, trip recorder, event bus, approvals
  llm/                model registry, router, transport
  guard/              injection classification, provider-text quarantine
  db/                 Mongo client (three-database facade), schema/ (the eleven collection specs), repositories/
  reports/            PDF rendering
frontend/             React app; e2e/ holds the Playwright specs
scripts/              init_db, migrate_to_v2, seed, seed_destinations, start/stop, e2e_server, contract checks
tests/                backend suites, fakes and recorded fixtures
docs/                 PROJECT_REFERENCE, ARCHITECTURE, DATABASE, TRAVEL_CONTRACT, PROVIDERS, SETUP, API_KEYS,
                      FRONTEND, FRONTEND_DESIGN
```
