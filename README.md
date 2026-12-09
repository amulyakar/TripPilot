# TripPilot

An autonomous travel planner. Describe a trip in one sentence, or fill in a short form. TripPilot finds real
flight prices, hotels, restaurants and sights, builds a day-by-day itinerary that is checked against your budget,
verifies every figure against its source, and books the flight and hotel **in the providers' sandboxes**, so no
money moves.

```
"Plan a trip from Delhi to Goa, departing 2026-12-20 and returning 2026-12-24,
 for 2 travellers with a total budget of INR 60000. Interests: beaches, seafood."
```

You get back a flight pair, a hotel, a budget, a morning/afternoon/evening plan for every day with weather and a
map, sandbox booking confirmations shown as boarding passes, a cited written plan, a "checked by code" panel and a
PDF report.

Python 3.14, FastAPI and MongoDB on the back; React 19, TypeScript, Vite and Tailwind on the front.

> **Sandbox only.** By default TripPilot cannot spend real money. Bookings are made in Duffel's test mode and
> LiteAPI's sandbox, and the code refuses to book at all if either key is not a sandbox key. See
> [Safety model](#safety-model).

---

## The screens

| Route | Screen | What it is for |
|---|---|---|
| `/login`, `/register` | Sign in, create an account | Split layout with brand art on the left. |
| `/` | **Plan** | The home screen. A search-bar style composer (from, to, dates, travellers, budget, interests, travel style: Cheapest, Budget-friendly or Luxury), or "describe it in your own words". Popular routes, your recent trips, how it works. |
| `/trips` | **My trips** | Every trip as a card, with search, status filters, sorting and pages. Rerun a trip or download its PDF from a card. |
| `/trips/:id` | **A trip** | One page, two phases. While the run is going: the eight steps ticking off live, an event log. When it is finished the whole plan is shown first and nothing is booked yet: flights and hotel (with buttons to change either, or to regenerate the whole plan), budget ring, map, day-by-day plan, weather, a Book button, then, once booked, budget ring, map, day-by-day plan, weather, boarding-pass bookings, the checks, the full written plan with numbered sources. |
| `/how-it-works` | **How it works** | The eight-step pipeline as a diagram, the partners behind it, and the safety rules. Built to be presented. |
| `/insights` | **Insights** | Your own numbers: trips planned, how many ended up booked, where you go, how your budgets hold up, how long planning takes. |
| `/settings` | **Settings** | Profile, travel defaults (home city, currency, interests), signed-in devices (sign one out), password, theme, and system status. |
| `/admin` | **Admin** | Administrators only: system health counts, users, and the audit log. |

Light and dark themes, a command palette (Ctrl or Cmd + K), and a layout that works from a phone to a desktop.
The frontend is described in [docs/FRONTEND.md](docs/FRONTEND.md).

---

## The pipeline: eight steps

Planning is **not** left to a model. A trip needs the same eight steps every time, so the task graph is fixed
(`agentflow/travel/plan.py`): it cannot produce a cycle, a missing final step, or a booking step that retries into a
double booking.

```
                     +--------------> 2 flights --+
                     |                            |
   1 intake ---------+--------------> 3 hotels  --+--> 5 itinerary --> 6 booking --+
 (critical)          |                            |     (critical)      (optional) |
                     +--------------> 4 places  --+          |                     |
                                       + weather             v                     v
                                                  2,3,4,5,6 -----> 7 verification --> 8 response
                                                                     (optional)       (critical)
```

| # | Step | What it does | Language model? | If it fails |
|---|---|---|---|---|
| 1 | Intake | Reads the request into a validated trip: cities, airports, dates, travellers, budget, currency, interests. Rejects past dates, a return before the departure, more than 9 travellers or 21 nights, a budget of zero or less. | One small structured call; regular expressions if it is unavailable | The run fails with a clear `Missing: ...` reason |
| 2 | Flights | Google Flights prices for both directions (via SerpApi), and whether Duffel's sandbox can book the route. | None | The plan continues without flights |
| 3 | Hotels | Bookable hotel rates for the whole stay (LiteAPI). | None | The plan continues without a hotel |
| 4 | Places | Restaurants and sights near the destination (Geoapify) and the weather (Open-Meteo). | None | The plan continues with fewer places |
| 5 | Itinerary | Picks the flights and the hotel and works out every total **in code**, then asks a model only to arrange days from a numbered list of real places. | One structured call; a deterministic arrangement if it is unavailable | The run fails (it is the heart of the plan) |
| 6 | Booking | Books the chosen flight and hotel in the sandboxes, once. | None | The plan stands; the booking section says what happened |
| 7 | Verification | Seven mechanical checks: sources are real links, every claim is cited, totals re-calculate, every claimed booking has a confirmed booking record. | None | The answer is flagged, not blocked |
| 8 | Response | Writes the final Markdown answer from the structured results. | None | The run fails |

Before any of this, a small prompt-injection classifier screens the request text (Groq's
`llama-prompt-guard-2-86m`). That makes at most three calls to Groq per trip: the screen, intake and the itinerary.
Everything else is code.

Two design rules run through all of it:

* **Money decisions are code, never a model.** Which flight, which hotel and every total are computed by the
  engine's calculator and recorded with their expression (`(5400 + 6100) * 2 = 23000`). The model arranges days and
  writes short notes; it never sees a price.
* **Every fact has a source.** Prices cite the Google Flights page, hotels cite a map link, places cite
  OpenStreetMap, weather cites Open-Meteo, bookings cite the provider's record. Anything that cannot be traced is
  labelled *unverified* in the answer, on screen and in the PDF.

The long version, including the evidence model and booking idempotency, is in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## Safety model

Real tickets cost real money and this is a student project, so booking is locked down in layers. Each is enforced in
code and covered by tests.

| Rule | Where |
|---|---|
| `TRAVEL_SANDBOX_ONLY=true` (default): booking is **refused** unless the Duffel token starts with `duffel_test_` **and** the LiteAPI key is a sandbox key (`sand_` or `sandbox_`). One live key refuses the whole booking. | Checked in the provider and again in the booking agent |
| Duffel's returned order must have `live_mode == false`. | Duffel provider |
| Nothing is booked when the plan is over budget, when the run was cancelled, or when there is neither a flight nor a hotel to book. | Booking agent |
| **Idempotent.** Each leg is claimed in the `bookings` collection under a unique `(trip_id, kind)` index before any provider call, so a retry or a re-delivered task cannot book twice. The booking step also has `max_retries = 0`, so a timeout cannot cause a second attempt. | `db/repositories/bookings.py`, `travel/plan.py` |
| **Review before booking** (`REVIEW_BEFORE_BOOKING=true`, the default): planning never books. The plan is shown first; the traveller can change the flight or hotel from the options already searched, then presses Book (`POST /api/workflows/{id}/book`). The same booking agent runs, behind every rule above. With it off, `AUTO_BOOK=true` books during the run and `AUTO_BOOK=false` asks for approval in the UI first; the prompt denies itself after 5 minutes. | Booking agent, `orchestrator/review.py`, approvals |
| A booking is only ever stated after its `bookings` record is `confirmed`. Every offer tried, and how it went, is kept in the record's `attempts`. | Booking agent, verification, response |
| Placeholder traveller details (date of birth, phone) are used only in the sandbox, and each is reported as a warning. | Booking agent |
| Every booking is labelled **SANDBOX** in the UI, the answer and the PDF, from the `sandbox` field of the result. | Frontend, response, PDF |

Going live is a deliberate act: set `TRAVEL_SANDBOX_ONLY=false` **and** replace both keys. Nothing in this repository
does that for you, and this README does not recommend it.

---

## Free APIs it uses

Everything runs on free tiers. Only Groq is required.

| Service | Used for | Key | Free limit | Without it |
|---|---|---|---|---|
| [Groq](https://console.groq.com) | The two language-model calls (intake, itinerary) and the prompt-injection screen | **Required** | Free tier: per-model tokens-per-minute limits and a daily request cap | The app will not start |
| [Open-Meteo](https://open-meteo.com) | Geocoding, weather forecast, "typical" weather from last year for far-off dates | None | Free for non-commercial use | No weather. A city missing from the built-in destination list cannot be located either, so its hotels and places are skipped |
| [SerpApi](https://serpapi.com) (Google Flights) | Real flight prices | Optional | **250 searches/month**, 50/hour | No flight prices, so the plan has no flights. Responses are cached in MongoDB, so a repeat costs nothing |
| [Duffel](https://duffel.com) | Flight booking in **test mode** | Optional | Test mode is free | Flights are priced but not booked |
| [LiteAPI](https://www.liteapi.travel) (Nuitee) | Hotel search and booking in the **sandbox** | Optional | Sandbox key is free | No hotels, no hotel booking |
| [Geoapify](https://www.geoapify.com) | Restaurants and sights | Optional | 3,000 credits/day, about 5 requests/second | No places in the itinerary |

The trip map uses OpenStreetMap's standard tiles. They need no key and no account. There is no web search in
TripPilot.

How to create each account, step by step: [docs/API_KEYS.md](docs/API_KEYS.md). Each provider degrades with a
warning in the run rather than a crash.

---

## Quick start (Windows)

You need Python 3.14, Node.js 20 or newer, and MongoDB Community Server running as a Windows service. A copy-and-paste, step-by-step guide for a new PC (with the MongoDB connection details) is
[SETUP.md](SETUP.md); the long version, including installing MongoDB, is [docs/SETUP.md](docs/SETUP.md).

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env        # then set GROQ_API_KEY and JWT_SECRET (see docs\API_KEYS.md)
.\scripts\start.ps1
```

`start.ps1` checks MongoDB, the virtualenv and `.env`, creates the database (`scripts\init_db.py`), starts the API
on <http://127.0.0.1:8000> and the UI on <http://127.0.0.1:5173> in the background (logs in `logs\`), waits until
`/health` answers, and prints the demo logins:

```
demo@trippilot.app   /  AgentFlowDemo2026
admin@trippilot.app  /  AgentFlowAdmin2026     (admin)
```

The addresses keep the `trippilot.app` domain of the engine TripPilot was built on; changing them would only
invalidate saved logins and the tests that pin them. Stop everything with `.\scripts\stop.ps1`; it stops exactly the
processes it started and confirms the ports are free.

### Manual start

```powershell
.\.venv\Scripts\python.exe -m scripts.init_db                           # database, indexes, demo accounts, destinations
.\.venv\Scripts\python.exe -m uvicorn agentflow.api.main:app --reload   # API on :8000
```

```powershell
cd frontend
npm install
npm run dev                                                             # UI on :5173
```

Optional: `python -m scripts.seed --with-runs` plans two demo trips through the real pipeline so the dashboard has
history. The providers and the model are replaced by recorded sample responses for that run, so it spends no quota
and the prices in those two trips are canned, not live.

Check what the server thinks is configured (booleans only, never key values):

```powershell
curl http://127.0.0.1:8000/health/ready
```

---

## The database

MongoDB, **three databases named from one prefix** (`MONGODB_PREFIX`, default `tp`), eleven collections, all about
travel (schema version 2): `tp_users` (who), `tp_travel` (what) and `tp_planner` (how each plan was made). The databases
store travellers, sessions, trips, plans, bookings and a record of each planning run. They never store what the language
model was asked or answered: no model names, no token counts, no prompts.

| Database | Collection | Holds |
|---|---|---|
| `tp_users` | `users` | Accounts, travel profile and preferences, trip counters |
| | `sessions` | One record per signed-in device |
| | `login_attempts` | Failed-sign-in counters (they expire on their own) |
| | `audit_log` | Security and booking audit trail (entries expire after 400 days) |
| `tp_travel` | `destinations` | 45 curated cities with airport codes and coordinates (reference data) |
| | `provider_cache` | Cached provider responses (they expire on their own) |
| | `trips` | The trip: what was asked, where it stands, headline numbers, a pointer to its latest run |
| | `itineraries` | The plan: options considered, choices, budget, days, sources, the written answer |
| | `bookings` | Flight and hotel reservations, at most one of each per trip |
| `tp_planner` | `runs` | One document per planning run: state, timings, step counts, warning count |
| | `run_steps` | One document per step of a run: status, attempts, timings, note, warnings |

```powershell
.\.venv\Scripts\python.exe -m scripts.init_db            # create or verify; safe to run any number of times
.\.venv\Scripts\python.exe -m scripts.init_db --explain  # also print why each index exists
```

**Looking at it in MongoDB Compass.** Connect to `mongodb://localhost:27017`, open the three databases
`tp_users`, `tp_travel` and `tp_planner`, and their eleven collections are listed. Each has an **Indexes** tab and a **Validation** tab showing its rules. A fresh
database holds the three demo accounts in `users` and 45 documents in `destinations`; `trips`, `itineraries` and
`bookings` fill as trips are planned.

An older database in the previous 13-collection layout is converted with a one-off, dry-run-by-default script:
`python -m scripts.migrate_to_v2`. Details, field tables and the reasoning are in
[docs/DATABASE.md](docs/DATABASE.md).

---

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q           # backend, offline, needs MongoDB
cd frontend; npm test                                   # frontend unit tests, offline
cd frontend; npm run test:e2e                           # browser, real stack, faked providers
```

* The default suites make **no network calls** and use no API quota. Groq and every travel provider are served by
  fakes and recorded fixtures.
* Backend tests use three real MongoDB databases, `<MONGODB_PREFIX>_test_users|travel|planner` (schema built once per
  session, emptied per test, dropped before and after the session); the end-to-end suite uses `<prefix>_e2e_users|travel|planner`
  and `python -m scripts.e2e_cleanup` (run automatically after Playwright) drops them. Your development databases are never touched.
* `scripts/e2e_server.py` is the Playwright backend: the real app, orchestrator and MongoDB, with the model and the
  travel providers faked.
* Offline fakes cannot notice when a real API changes. `scripts/live_contract_check.py` checks the Groq assumptions
  against the live service, and `scripts/travel_contract_check.py` makes one cheap call per travel provider (SerpApi
  only with `--include-serpapi`, which spends one of the 250 monthly searches). Neither runs in CI; run them by hand.

---

## Project layout

```
agentflow/
  api/            FastAPI app; routes (auth, workflows, stream, approvals, analytics, admin, destinations, health);
                  views.py (turns stored trips into the JSON the frontend reads); queries/ (owner-scoped reads, analytics)
  agents/         the eight pipeline agents (intake, flights, hotels, places, itinerary, booking, verification, response)
  auth/           passwords, access tokens, sessions (rotation, reuse detection), login throttle, profile validation
  travel/         trip models, the fixed plan, money rules, itinerary builder, evidence helpers, sandbox guards,
                  provider cache, data/destinations.json, providers/ (Open-Meteo, SerpApi, Duffel, LiteAPI, Geoapify)
  orchestrator/   DAG executor, trip recorder (what is persisted), in-memory event bus, approvals
  llm/            Groq model registry, router with failover between models, transport
  guard/          prompt-injection classifier, quarantine of provider text
  db/             client (the three-database facade), schema/ (the eleven collection specs), repositories/
  reports/        PDF trip report
frontend/         React app (src/app, pages, features, ui, lib, api) and Playwright specs (e2e/)
scripts/          init_db, migrate_to_v2, seed, seed_destinations, start/stop, e2e_server,
                  live_contract_check, travel_contract_check
tests/            backend suites, fakes (tests/fakes), recorded fixtures (tests/fixtures)
docs/             PROJECT_REFERENCE, ARCHITECTURE, DATABASE, TRAVEL_CONTRACT, PROVIDERS, SETUP, API_KEYS,
                  FRONTEND, FRONTEND_DESIGN
```

The Python package keeps its original internal name, `agentflow`; the product name is TripPilot.

---

## Limits and honesty

Read this before you demo it or rely on it.

* **Bookings are not real.** They are test records in two vendors' sandboxes. No ticket or room exists, and no money
  moves. The sandbox also uses its own fictional fares (Duffel's test airline, priced in EUR), so the **booked amount
  differs from the planned price**, which comes from Google Flights; the booking section says so.
* **Placeholder passenger data.** The app does not collect a date of birth or a phone number, so the sandbox booking
  uses placeholders for them and says so in a warning. Live booking would need a real passenger-details step, which
  does not exist.
* **Flights need SerpApi's 250 searches a month.** Responses are cached (`PROVIDER_CACHE_TTL_MINUTES`, default 12
  hours), but a demo that tries many new routes can use the quota up. Without a key there are no flight prices.
* **Sandbox hotel stock is patchy.** Some cities, Goa in particular, have few hotels with a rate.
* **Far-off dates have no forecast.** Beyond the forecast window the weather shown is typical conditions from last
  year, and it is labelled that way.
* **Small trips only.** Up to 9 travellers and 21 nights, one currency per trip (INR unless the request says
  otherwise). There is no multi-city, no cancellation or amendment flow, no seat or baggage choice.
* **The model can be wrong about words, not numbers.** It arranges the days and writes short notes from a numbered
  list of real places. It cannot name a venue that was not listed, and any note that quotes a price is blanked. If it
  is unavailable, a plain deterministic arrangement is used and a warning says so.
* **Verification annotates; it does not block.** A claim it cannot trace is flagged, and the run completes with
  warnings.
* **Single process, in-memory run state.** The live events and pending approvals live in memory. A restart marks
  in-flight runs `interrupted`. One trip at a time is the intended load. Localhost only: TLS and `SameSite=None` are
  out of scope. There is no email, so no verification mail or password reset.
* **Free-tier dependence.** Groq's daily request cap and per-minute token limits apply to every call to it, and the
  router can only move work between models, not create quota. The map uses OpenStreetMap's public tile server, which
  is fine for a demo; a public deployment should use a tile provider with its own key.
