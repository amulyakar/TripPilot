# TripPilot: complete project reference

Written for the person presenting this project (a college presentation) and for a reviewer reading it cold.
Every number, version and endpoint below was read from the code, the installed packages, or a command run on
2026-11-15, after the database was restructured (schema version 2) and the frontend was rebuilt. Where a figure comes
from an earlier live run (timings, provider behaviour), it says so.

**Contents**
1. The project in one minute
2. Key numbers
2a. Where the data lives (for the presentation)
3. Architecture
4. Technology stack (backend, frontend, database, AI, testing, tooling)
5. External APIs (every one, in detail)
6. The AI design: where models are used and where they are not
7. The eight-step pipeline
8. Reliability: what happens when things fail
9. Safety: why a bad booking cannot happen
10. Trust: evidence, citations and verification
11. Data model (MongoDB: three databases, eleven collections)
12. Security
13. Backend contract for the frontend (endpoints, payloads, live events)
14. The frontend (structure, design system, signature components)
15. Configuration reference (`.env`)
16. Testing and quality
17. Problems we hit and how we fixed them (good slide material)
18. Limitations and future work
19. Demo script
20. Questions an examiner is likely to ask, with answers
21. Suggested slide outline
22. How it was built

Companion documents in `docs/`: [DATABASE.md](DATABASE.md) (the schema and the reasoning behind it),
[ARCHITECTURE.md](ARCHITECTURE.md) (how a request flows), [TRAVEL_CONTRACT.md](TRAVEL_CONTRACT.md) (exact data
shapes), [PROVIDERS.md](PROVIDERS.md) (every API in depth), [FRONTEND.md](FRONTEND.md) (developer guide),
[FRONTEND_DESIGN.md](FRONTEND_DESIGN.md) (design brief and as-built notes), [SETUP.md](SETUP.md),
[API_KEYS.md](API_KEYS.md).

---

## 1. The project in one minute

**TripPilot is an autonomous travel agent.** You type or select a trip (origin, destination, dates, travellers,
budget, interests). A pipeline of eight steps then, with no further input:

1. understands and validates the request,
2. searches real flight prices, hotels, restaurants, sights and weather **in parallel**,
3. chooses a flight and a hotel inside your budget (in code, with checked arithmetic),
4. builds a day-by-day itinerary,
5. **books the flight and the hotel**,
6. checks its own work, and
7. returns a cited answer, a live view of the whole process, and a PDF.

**The honest framing for the presentation:** the planning uses real data (real Google Flights prices, real hotels,
real places, real weather). The booking is real API calls to real providers, but in their **free sandbox/test
modes**, so a genuine booking reference comes back and no money moves. The same code runs against live keys; what
would be needed for real purchases is stated in section 18.

**Why it is not "a chatbot with a prompt":** a language model is used in two places (reading the request and
arranging the days), plus a small classifier that screens the request for prompt injection. Prices, totals, choices,
booking and the final answer are produced by code, because a model that is usually right about arithmetic is wrong
often enough to overspend someone's budget, and a model asked to "write up the booking" can announce a booking that
never happened.

---

## 2. Key numbers

| Item | Value |
|---|---|
| Pipeline | **8 steps** (intake, flights, hotels, places, itinerary, booking, verification, response), a fixed graph |
| External services | 6: Groq, Open-Meteo, Geoapify, SerpApi, Duffel, LiteAPI (Open-Meteo needs no key) |
| Travel APIs | 5 (one needs no key) |
| Groq models | 3 text models in failover chains, 2 prompt-injection classifiers |
| Model calls per trip | **2 language-model calls** (intake, itinerary) **+ 1 classifier call** to screen the request |
| Cost per trip | **$0** on free tiers |
| Time per trip | about **60 s** when the first booking attempt succeeds, about **100 s** when a partner-airline sandbox fails and a fallback is needed (live runs on 2026-11-15, before the restructure; the pipeline did not change) |
| Backend app code | 105 Python files, about 20,600 lines (`agentflow/`) |
| Scripts | 10 Python files and 2 PowerShell scripts, about 2,700 lines |
| Frontend source | 201 TypeScript and TSX files, about 26,500 lines, plus about 840 lines of CSS |
| Test code | 111 backend Python files (84 test modules plus fixtures and fakes), about 24,100 lines; 49 frontend test files, about 10,000 lines; end-to-end specs and support in `frontend/e2e/` (10 files) |
| Tests | **2,284 backend + 747 frontend + 159 end-to-end = 3,190**, all passing (12 more end-to-end tests are parked as known issues, see section 16) |
| HTTP endpoints | **28** (counted from the application's OpenAPI schema) |
| MongoDB | **9 collections, 28 indexes** (7 unique, 4 expiring on their own), a validator on every collection, `schema_version: 2` on every document |
| Curated destinations | 45 cities (37 in India, 8 elsewhere), coordinates and airport codes verified when seeded |
| Python dependencies | 13 runtime + 3 test, all version-pinned |
| Frontend dependencies | 30 runtime + 16 development |

Line counts include comments and blank lines. Counts were taken with `find` and `wc -l` over the new tree on
2026-11-15 and will drift as the code changes.

---

## 2a. Where the data lives (for the presentation)

TripPilot keeps its data in **MongoDB, three databases, eleven collections**: `tp_users` (who), `tp_travel` (what) and
`tp_planner` (how each plan was made), named from one prefix (`MONGODB_PREFIX`, default `tp`). The rule behind the layout: the
databases store **what a traveller would recognise** (people, trips, plans, bookings) and, in `tp_planner`, **which steps ran
and how long they took**, but **nothing about what the language model was asked** (no model names, no token counts, no prompts, no raw search dumps, no tool-call logs).

| Collection | In plain words | What a viewer sees in Compass |
|---|---|---|
| `users` | Who can sign in: name, email, role, home city and travel defaults, how many trips and bookings so far | 3 documents after `init_db` (admin, demo, student). `password_hash` is an argon2id hash, never a password |
| `sessions` | One record per device that is signed in right now | One document per sign-in, with `device.browser`, `device.os`, `device.ip` and an expiry. `token_hash` is a SHA-256 of the refresh token, never the token |
| `login_attempts` | A counter of failed sign-ins per email and address, which disappears after 15 minutes | Usually empty; a document appears after a wrong password |
| `audit_log` | A diary of security and booking events: sign-ins, failures, devices revoked, requests blocked, bookings confirmed | `event`, `user_id`, `detail`, `created_at`, newest on top when sorted. Entries expire after 400 days |
| `destinations` | The 45 cities the trip form suggests, with airport codes, coordinates, aliases and tags | 45 documents; `location` is a GeoJSON point, `aliases` holds names such as "Bombay" |
| `provider_cache` | Saved answers from the flight, hotel, places and weather providers, so a repeat search costs nothing | Documents with a `key` such as `serpapi:google_flights:DEL:GOI:2026-12-20:INR:v1` and an `expires_at` |
| `trips` | One document per trip request: what was asked, where it stands, the headline numbers, a pointer to how planning went | `status`, `request`, `headline`, `latest_run_id` and `planning_state` |
| `runs` (in `tp_planner`) | One document per planning run: state, timings, step counts, warning count | `state`, `duration_ms`, `steps_summary` |
| `run_steps` (in `tp_planner`) | One document per step of a run: exactly eight per run | `key`, `order`, `status`, `attempts`, `duration_ms`, `note` |
| `itineraries` | The plan itself, one per trip: options considered, choices, budget, days, sources, the written answer | `options`, `selection`, `budget`, `days`, `sources`, `summary_markdown` |
| `bookings` | The reservations: at most one flight and one hotel per trip | `kind`, `status`, `reference.code`, `sandbox: true`, and `attempts`, each offer tried and how it went |

Four moments worth showing in Compass during the demo:

1. **A trip.** Open `tp_travel.trips`, expand one document, then open `tp_planner.run_steps` and filter by its `trip_id`: eight
   steps, each with a status, a duration and a one-line note. Those documents are the entire record of "how it went".
2. **The booking guard.** Open `bookings`, then the Indexes tab: `bookings_trip_kind_unique`. The database itself
   refuses a second booking for the same leg of the same trip.
3. **A device.** Open `sessions` after signing in from two browsers: two documents. Revoke one in Settings and its
   `revoked_at` fills in.
4. **The diary.** Open `audit_log` and sort by `created_at`: the sign-in, the trip request, the booking.

---

## 3. Architecture

```
Browser  (React + TypeScript, Vite)
   |   REST for commands      SSE (server-sent events) for live progress
   v
FastAPI  (Python 3.14, async)
   |-- Auth          JWT access token + rotating refresh token, one session record per device, argon2id, roles
   |-- Guard         prompt-injection classifier screens the request before anything runs
   |-- Plan          fixed 8-step graph, built in plain code
   |-- Orchestrator  asyncio executor: parallel steps, timeouts, retries, partial failure
   |     |-- Recorder     writes the trip and its itinerary as steps finish (the booking step writes bookings)
   |     `-- Event bus    in memory only: the live stream, plus a short history for a browser that reconnects
   |-- Agents        intake . flights . hotels . places . itinerary . booking . verification . response
   |-- Providers     Open-Meteo . SerpApi . Duffel . LiteAPI . Geoapify   (each optional, none ever raises)
   |-- Model router  Groq models in failover chains (in memory; nothing stored or shown)
   |-- Read layer    views.py turns stored trips into the JSON the frontend reads
   |-- Report        PDF generated on demand from the stored record
   v
MongoDB 9 (standalone)   databases: tp_users, tp_travel, tp_planner (eleven collections)
```

**The trip graph (a DAG, so the independent searches run in parallel):**

```
                 +--> 2 flights --+
1 intake --------+--> 3 hotels  --+--> 5 itinerary --> 6 booking --> 7 verification --> 8 response
                 +--> 4 places  --+
```

**Write side and read side.** The executor and its recorder *write* trips, itineraries and bookings
(`agentflow/orchestrator/`, `agentflow/db/repositories/`). The HTTP routes *read* them through
`agentflow/api/queries/` and turn them into the JSON the frontend expects in `agentflow/api/views.py`. The two sides
share only the document shapes in [DATABASE.md](DATABASE.md).

**Design patterns worth naming on a slide**

| Pattern | Where |
|---|---|
| Ports and adapters (interfaces + vendor implementations) | `providers/base.py` defines the Protocols; each vendor class implements one |
| Dependency injection | providers, model router and database are injected, so tests never reach the internet |
| Directed acyclic graph executor | steps declare dependencies; the ready set runs in parallel under a semaphore |
| Write side and read side | the recorder writes trips and plans; `views.py` reads them into the frontend's shapes |
| Event-driven live updates | in-process event bus streamed over SSE; a finished trip replays events synthesised from its stored steps |
| Idempotency by database constraint | unique index `(trip_id, kind)` on `bookings` |
| Atomic rotation | one `find_one_and_update` swaps a session's refresh-token hash; a spent hash proves reuse |
| Cache-aside with TTL index | `provider_cache` (protects the 250-search SerpApi quota) |
| Evidence model | every fact is a "claim" bound to a source or a calculation |
| Graceful degradation | every provider is optional; a failure becomes a warning, not a crash |

---

## 4. Technology stack

### 4.1 Backend

| Technology | Version | What it does here | Why this choice |
|---|---|---|---|
| **Python** | 3.14.7 | Whole backend | async/await, type hints, rich ecosystem |
| **FastAPI** | 0.162.5 | REST API, SSE endpoint, dependency injection, automatic docs at `/docs` | async-first, pydantic validation built in |
| **Uvicorn** (`[standard]`) | 0.54.0 | ASGI server, `--reload` in development | the standard FastAPI server |
| **Pydantic** | 2.14.3 | Request and response validation, plan and settings models | strict typing at the boundaries |
| **pydantic-settings** | 2.16.2 | Reads `.env` into a typed `Settings` object | one place for configuration, fails fast on missing secrets |
| **PyMongo** (`AsyncMongoClient`) | 4.19.0 | Async MongoDB access | the official async driver (Motor is deprecated) |
| **Groq SDK** | 1.7.0 | Calls the language models and the classifier | very fast inference, free tier |
| **httpx** | 0.28.1 | All outbound HTTP to the travel APIs | async, timeouts, mockable transport for tests |
| **argon2-cffi** | 25.1.0 | Password hashing (argon2id) | current best practice |
| **PyJWT** | 2.15.1 | Signs and verifies access tokens | standard |
| **structlog** | 26.1.0 | Structured JSON logs with a correlation id per request | lets one request be pulled out of interleaved logs |
| **tiktoken** | 0.14.0 | Counts tokens to split a long request into chunks for the injection classifier, and to size a call against a model's rate limit | avoids silently truncating what the classifier must read |
| **ReportLab** | 5.1.0 | Generates the PDF report | pure Python, no browser needed |
| **email-validator** | 2.3.0 | Validates registration emails | strict validation |

13 runtime packages, all pinned in `requirements.txt`. Web search (Tavily, ddgs), `python-multipart` and the generic
research pipeline were removed.

### 4.2 Frontend

Versions are the installed ones, read from `frontend/node_modules/<package>/package.json`.

| Technology | Version | Role |
|---|---|---|
| **React** / **React DOM** | 19.3.1 | UI library |
| **TypeScript** | 5.7.3 | Static typing across the UI |
| **Vite** | 6.4.5 | Dev server (proxies `/api` and `/health` to the backend) and production build |
| **Tailwind CSS** | 3.4.19 | Styling, with CSS-variable design tokens (dark by default, light theme supported) |
| **React Router** (`react-router-dom`) | 7.18.5 | Pages, lazy routes, protected routes |
| **TanStack Query** | 5.107.1 | Server state: fetching, caching, polling |
| **axios** | 1.21.0 | HTTP client with a single-flight silent token refresh |
| **Motion** (`motion/react`) | 14.14.0 | Animation, honouring reduced motion |
| **Radix UI** | dialog 1.3.1, dropdown-menu 2.2.1, popover 1.3.1, select 2.4.1, slider 1.6.1, switch 1.4.1, tabs 1.2.1, tooltip 1.4.1 | Accessible primitives under the UI kit |
| **class-variance-authority**, **clsx**, **tailwind-merge** | 0.7.1, 2.1.1, 3.7.0 | Component variants and class merging |
| **cmdk** | 1.1.1 | The command palette |
| **sonner** | 2.0.8 | Toasts |
| **react-day-picker**, **date-fns** | 10.0.2, 4.4.0 | The date-range picker |
| **Leaflet**, **react-leaflet** | 1.9.4, 5.0.0 | The itinerary map |
| **Recharts** | 3.10.1 | Insights charts |
| **react-markdown**, **remark-gfm** | 10.1.0, 4.0.1 | Renders the written plan |
| **lucide-react** | 0.468.0 | Icons |
| **Fraunces**, **Inter**, **JetBrains Mono** (`@fontsource-variable/*`) | 5.3.0 each | Display serif, UI sans, mono for codes and times |
| **PostCSS + Autoprefixer** | 8.5.32 / 10.6.2 | CSS pipeline |

30 runtime and 16 development packages in `frontend/package.json`.

### 4.3 Database

| | |
|---|---|
| **MongoDB** | 9.0.4, standalone local install (Windows service) |
| Databases | `tp_users`, `tp_travel`, `tp_planner` (the test suite uses `tp_test_*`, the end-to-end suite `tp_e2e_*`, all dropped by the suites themselves) |
| Constraint | standalone means **no multi-document transactions and no change streams**, so every state change is a single-document atomic operation and live updates use an in-process event bus |

### 4.4 AI / language models (Groq)

| Model | Role |
|---|---|
| `openai/gpt-oss-120b` | strong tier: arranging the itinerary's days; last resort for the fast tier |
| `openai/gpt-oss-20b` | fast tier: reading the trip request (intake); second choice for the strong tier |
| `qwen/qwen3.8-27b` | third in both chains; a different vendor, so one vendor's outage does not stop the product |
| `meta-llama/llama-prompt-guard-2-86m` | prompt-injection classifier (the 22m version is its fallback) |

Detail in section 6.

### 4.5 Testing

| Tool | Version | Used for |
|---|---|---|
| **pytest** + pytest-asyncio + pytest-cov | 9.2.0 / 1.4.1 / 7.0.0 | backend unit and integration tests (real MongoDB in a `_test` database) |
| **Vitest** | 3.2.7 | frontend unit tests |
| **Testing Library** (React 16.3.3, user-event 14.6.10, jest-dom 6.9.1) | | component tests |
| **MSW** (Mock Service Worker) | 2.15.0 | fakes the backend in frontend tests |
| **jsdom** | 25.0.1 | browser environment for Vitest |
| **Playwright** | 1.65.0 | browser end-to-end tests against the real app |

### 4.6 Tooling and environment

| | |
|---|---|
| OS / shell | Windows 11, PowerShell scripts for start and stop |
| Node.js / npm | 24.21.0 / 11.19.0 |
| Editor / AI assistant | VS Code with Claude Code |
| CI | a GitHub Actions workflow file (`.github/workflows/ci.yml`) with backend, frontend and end-to-end jobs |
| Scripts | `start.ps1`, `stop.ps1` (one-command run), `init_db.py`, `migrate_to_v2.py`, `seed.py`, `seed_destinations.py`, `travel_contract_check.py`, `live_contract_check.py`, `e2e_server.py` |

---

## 5. External APIs (all of them, in detail)

Six external services. The five travel APIs sit behind interfaces in `agentflow/travel/providers/base.py`, so a
vendor can be swapped without touching an agent.

### Summary

| # | Service | Used for | Auth | Free allowance | Cached | Real or sandbox |
|---|---|---|---|---|---|---|
| 1 | **Groq** | The two language-model calls and the injection screen | API key | free tier: per-model tokens per minute and a daily request cap | no | real |
| 2 | **SerpApi** (Google Flights) | real flight prices | `api_key` query param | **250 searches/month** | **yes (12 h, MongoDB)** | real prices |
| 3 | **Duffel** | flight booking | `Authorization: Bearer duffel_test_...` | sandbox free, unlimited test balance | no | **sandbox** |
| 4 | **LiteAPI** (Nuitee) | hotel search and booking | `X-API-Key: sand_...` | sandbox free, 5 req/s | no | **sandbox** |
| 5 | **Geoapify** | restaurants and sights | `apiKey` query param | 3,000 credits/day, about 5 req/s | no | real data |
| 6 | **Open-Meteo** | geocoding and weather | none | free for non-commercial use (about 10,000 calls/day) | no | real data |

The map on the trip page is drawn with **OpenStreetMap's standard tiles**, which need no key and no account.
Geoapify's own map tiles are not used. Web search (Tavily) is not part of TripPilot.

### 5.1 Groq

* Models and chains in section 6. Limits are per model, so when one model is rate limited the router moves the call to
  the next model in the chain.
* Used for: intake extraction, itinerary arrangement, prompt-injection screening.

### 5.2 SerpApi: Google Flights

* `GET https://serpapi.com/search.json?engine=google_flights&type=2&adults=1&departure_id=DEL&arrival_id=GOI&outbound_date=YYYY-MM-DD&currency=INR&hl=en&gl=in`
* One-way, one adult, so the price is unambiguously **per person per direction**. A round trip is two searches; code
  multiplies by travellers.
* Keeps up to 5 options per direction: Google's own "best" first, topped up with the cheapest others.
* Each citation links to the real Google Flights page (`search_metadata.google_flights_url`).
* A search takes about 6.5 s. Some listed flights have no price and are skipped. Connecting flights live in
  `other_flights`.
* **Quota protection:** every successful response is cached in MongoDB (`provider_cache`) for 12 hours, so a repeated
  query costs **zero** searches, even after a restart.

### 5.3 Duffel: flight booking (sandbox)

* Endpoints used: `GET /places/suggestions` (airport lookup), `POST /air/offer_requests` (search), `POST /air/orders`
  (book).
* Headers: `Authorization: Bearer duffel_test_...`, `Duffel-Version: v2`.
* Test mode gives an unlimited balance, so orders pay instantly with no money moving. Each order returns a
  six-letter `booking_reference` and `live_mode: false`.
* What the sandbox really does (observed 2026-11-15): every route returns offers, **priced in EUR**, from real airline
  names with fake inventory plus Duffel's own test airline **Duffel Airways (ZZ)**. Offers expire after 30 minutes.
  Partner-airline offers often fail to book (a 60-second timeout, a 502 "airline internal_error", "select another
  offer"), which is why booking falls back to other offers (section 8).
* Verified routes (offers returned, cheapest, one-way): Delhi to Goa 45, 81 EUR; Delhi to Mumbai 105, 68 EUR; Mumbai to
  Bengaluru 80, 58 EUR; Delhi to Jaipur 44, 38 EUR; Delhi to Paris 159, 250 EUR; Delhi to Dubai 56, 110 EUR.

### 5.4 LiteAPI (Nuitee): hotels (sandbox)

* Base `https://api.liteapi.travel/v3.0`, header `X-API-Key`. Sandbox keys start with `sand_`.
* Search: `GET /data/hotels` (hotel ids and details) then `POST /hotels/rates`. Booking: `POST /rates/prebook` then
  `POST /rates/book`.
* Sandbox payment method that works: `payment: {"method": "ACC_CREDIT_CARD"}` (every sandbox key carries a hidden test
  card).
* **INR works** for search and booking. The sandbox confirmation code is literally `test`.
* Engineering findings: `maxRatesPerHotel: 1` cut a 50-hotel response from **9.5 MB / 9 s to 149 KB / 3 s**. "No
  availability" arrives as HTTP 200 with an error body. Booking needs **one guest entry per room**.
* Sandbox availability is patchy: Goa has only 9 hotels with a rate; Mumbai about 87, Bengaluru about 45, Jaipur about
  63.

### 5.5 Geoapify: places

* `GET https://api.geoapify.com/v2/places?categories=...&filter=circle:lon,lat,radius&bias=proximity:lon,lat&limit=...&apiKey=...`
* Restaurants and cafes (`kind: food`) and sights (`kind: sight`), chosen from the user's **interests** through a tested
  mapping (beach to `beach`; history to heritage and forts; museums; nature; shopping; nightlife; temples; adventure;
  family).
* Every category string was checked against the live API (it answers 400 for an unknown one) and a test pins the set.
* Unnamed places are dropped, duplicates removed, results sorted nearest-first. **Attribution required:** "Places by
  Geoapify / OpenStreetMap contributors".

### 5.6 Open-Meteo: geocoding and weather

* Forecast covers today to +15 days. Beyond that the app shows **typical weather taken from the same dates last year**
  (archive API), clearly labelled `is_forecast: false`.
* Cities in the `destinations` collection (45 of them) are located from that collection, with no geocoding call. The
  geocoder is the fallback for any other city. Quirk: it indexes villages, so "Goa" returns villages in Rajasthan and
  the Philippines; a small alias table in the provider fixes the known cases (Goa to Panjim, Bangalore to Bengaluru).
  **Attribution:** Open-Meteo.com, CC BY 4.0.

### Why these providers (and not Amadeus)

Amadeus Self-Service was the usual free choice for student projects. It was **shut down on 17 July 2026** (reported by
several third-party sources; Amadeus's own wording was not found). Google offers no public flights API. So the design
uses SerpApi for real prices, Duffel for bookable sandbox flights and LiteAPI for hotels. That is why flights are a
**hybrid**: real prices for the plan, a matching sandbox flight for the booking.

### What a missing key does

Every travel key is optional. A missing or failing provider becomes a warning on that step, and the rest of the trip
still completes (for example: no hotel provider gives an itinerary with a flight and a clear "hotel search failed"
note). Only the Groq key and the JWT secret are required to start the application.

---

## 6. The AI design: where models are used and where they are not

| Component | Uses a model? | Which |
|---|---|---|
| Request screen (prompt injection) | yes, a small classifier | `llama-prompt-guard-2-86m`, the 22m version as fallback |
| 1 Intake | **yes, one structured call** | fast tier: gpt-oss-20b, then qwen3.8-27b, then gpt-oss-120b |
| 2 Flights, 3 Hotels, 4 Places | no | plain code calling APIs |
| 5 Itinerary | **yes, one structured call** | strong tier: gpt-oss-120b, then gpt-oss-20b, then qwen3.8-27b |
| 6 Booking | no | plain code |
| 7 Verification | no | seven mechanical checks in code |
| 8 Response | no | deterministic Markdown |

So a trip makes two small language-model calls and one classifier call. Everything else, including every price,
every total and every booking decision, is code.

**What the model is allowed to do, and what it is not**
* Intake: extract fields from free text. Code then validates everything (dates, past dates, party size, budget). If the
  model is unavailable, the trip form's sentence is read with regular expressions and a warning says so.
* Itinerary: arrange days from a **numbered list of real places**. It returns a place **index**, so it cannot invent a
  venue; an invalid index is dropped. A note that quotes a price is blanked. The model **never sees a price** and never
  writes one.
* If the model is down or returns junk, a deterministic round-robin builder produces the itinerary and a warning says
  so. A model outage costs polish, not the trip.

**The router** (`agentflow/llm/`) sends each call to the first model in its tier's chain and fails over to the next
when a model is failing or rate limited. It keeps its bookkeeping in memory. Nothing about a call (model, tokens,
timing, cost) is stored in the database or shown in the product.

**Prompt-injection defence**
* The classifier screens the request first, in overlapping chunks (its window is 512 tokens), and blocks at a score of
  0.5 or more. A blocked request is refused with a clear message and written to the audit log as `trip_blocked`.
* Text from outside (place names written by strangers on OpenStreetMap) is quarantine-checked, cleaned and fenced as
  untrusted data before the itinerary prompt sees it.
* The classifier **fails open** if it is unavailable, and records that in the audit log as `screening_degraded`. This is
  a stated trade-off: a small model having a bad minute should not stop the product accepting work, and the structural
  defences on provider text still apply.

---

## 7. The eight-step pipeline

| # | Step (agent) | Job | Depends on | Critical? | Timeout | Retries | Model |
|---|---|---|---|---|---|---|---|
| 1 | **Intake** (`intake_agent`) | Extract and validate the trip; look cities up in `destinations`, else resolve airports (Duffel) and coordinates (Open-Meteo) | none | critical | 60 s | 1 | fast |
| 2 | **Flights** (`flight_agent`) | Google Flights prices for outbound and return; check the route is bookable in the sandbox | 1 | optional | 90 s | 1 | none |
| 3 | **Hotels** (`hotel_agent`) | Bookable hotel rates for the whole stay | 1 | optional | 90 s | 1 | none |
| 4 | **Places** (`places_agent`) | Restaurants, sights, weather | 1 | optional | 90 s | 1 | none |
| 5 | **Itinerary** (`itinerary_agent`) | Choose flight and hotel, do the budget maths, arrange the days | 2, 3, 4 | critical | 120 s | 1 | strong |
| 6 | **Booking** (`booking_agent`) | Book the flight and hotel in the sandboxes | 5 | optional | 360 s | **0** | none |
| 7 | **Verification** (`verification_agent`) | Check the work (7 mechanical checks) | 2 to 6 | optional | 120 s | 1 | none |
| 8 | **Response** (`response_agent`) | Compose the final cited answer | 1 to 7 | critical | 60 s | 1 | none |

The booking timeout is 360 s unless `APPROVAL_TIMEOUT_SECONDS + 60` is larger, capped at 600 s, because a step's
timeout wraps the whole agent, including a person deciding whether to approve.

**Why the plan is fixed, not generated by a model:** a trip needs the same steps every time. Asking a model for a graph
would add a failure path (a malformed or cyclic plan) and buy nothing. It also lets one property be set by
construction: **booking has zero retries**, so a timeout can never cause a second booking.

**Money decisions are made in code** (`agentflow/travel/money.py`):
* Flights: cheapest per person per direction. If several fares are within **10%** of the cheapest, prefer the outbound
  that leaves earliest and the return that leaves latest (between 05:30 and 23:00), so a few rupees do not cost a day
  of the trip.
* Hotel: the best-rated one that fits `budget - flights - 25% of budget`. That 25% is held back for food, transport
  and activities. If none fits, the cheapest. An overrun is **reported**, never hidden.
* Totals: `spent = flights + hotel`, `remaining = budget - spent`, `daily allowance = remaining / days`,
  `within_budget = remaining >= 0`. Every figure is computed by an AST-restricted calculator (no `eval`) and re-checked
  by verification.

**Example run (Delhi to Goa, 20 to 24 Dec 2026, 2 travellers, INR 60,000):** flights INR 39,604 (IndiGo 17:10 out,
22:30 back), hotel INR 7,164.83, spent 46,768.83, remaining 13,231.17 (2,646.23 a day). Booked in the sandboxes: Duffel
reference `YK2QYW`, LiteAPI status CONFIRMED. About 100 s (live run, 2026-11-15).

---

## 8. Reliability: what happens when things fail

| Failure | What the system does |
|---|---|
| A provider key is missing or the provider is down | that step reports a warning; the pipeline continues with what exists |
| A partner airline's sandbox rejects the booking (timeout, 502, "select another offer") | tries up to **3 offers**: the closest to the chosen flight, then Duffel's own test airline, then the next closest. Every failed attempt is kept in the booking's `attempts` |
| The itinerary model is unavailable or returns junk | deterministic itinerary builder, with a warning |
| The intake model is unavailable | the trip form's sentence is parsed with regular expressions |
| A model is rate limited or failing | the router moves to the next model in the chain |
| A hotel does not fit the budget | the cheapest is chosen and the note says why; an overrun is stated |
| The flight booking fails | the hotel is **not** booked ("a hotel without the flight would leave the trip half arranged") |
| Hotel fails after the flight booked | reported honestly as a **partial** booking; the trip ends `partially_booked` |
| The server restarts mid-run | on startup every trip still `queued` or `running` is marked `interrupted`: steps left running become `failed`, steps not yet started become `skipped`. A booking left `pending` is deliberately left alone, because the provider may already have booked |
| Writing a record fails while a trip runs | the run continues; the failure is logged. Recording never fails a trip |
| Same query repeated | served from the MongoDB cache, zero API calls |
| Browser closed during a run | the run continues. Reopening replays the events: from the in-memory buffer while the run is live, synthesised from the stored steps afterwards |
| Planning fails before the executor starts | the trip is closed as `failed` and the event stream is ended, so the page never spins forever |

Providers **never raise**: every outcome is `ProviderResponse(ok, data, warnings, source_url)`. The HTTP layer has
per-vendor timeouts (15 s default; SerpApi 30 s, LiteAPI rates 40 s, Duffel offers and orders 60 s), retries one
transient fault, honours `Retry-After`, and **never retries a booking POST after a timeout or 5xx** (the order may
already exist).

---

## 9. Safety: why a bad booking cannot happen

Booking is the only step that spends money, so every rule is a refusal first. Nothing is booked unless **all** hold:

1. **Sandbox keys only** (`TRAVEL_SANDBOX_ONLY=true`, the default): the Duffel token must start `duffel_test_`, the
   LiteAPI key must start `sand_` or `sandbox_`. Checked in the agent, again before each provider call, again inside the
   provider, and the order Duffel returns must have `live_mode == false`. A guard in one place can be removed by one
   refactor; a guard in four places cannot.
2. The plan is **within budget**.
3. The run was **not cancelled**.
4. There is **something to book**.
5. The leg has **not been booked already** (idempotency, below).
6. If `AUTO_BOOK=false`: a person **approved** (a `book_trip` prompt that denies itself after 300 s, recorded as
   `booking_denied` in the audit log).

**Idempotency enforced by the database.** A "check then book" read loses a race when two deliveries of the same step
arrive together. So the check is a write: the agent *claims* a leg by inserting a `pending` record in `bookings` under
a **unique index on `(trip_id, kind)`**. The database refuses the second insert, so only one caller ever reaches the
provider. A booking record is `pending` (claimed), `confirmed`, `failed` (the provider reported that no order was
created, so a retry may claim the leg again) or `cancelled`. A `pending` record that never finished is **left alone on
purpose** (the provider may have booked before the process died), which needs a human to look. Together with zero step
retries and no retry after send, no slow response can lead to a second order.

**Honest reporting.** Each leg is `booked`, `skipped` or `failed`, and the whole booking is `booked`, `partial`,
`skipped` or `failed`. Passenger details beyond the account holder are documented placeholders (allowed only in the
sandbox; with live keys the agent refuses until a real passenger-details step exists). Each placeholder is reported as a
warning.

**Mutation-tested.** During the build the sandbox guard, the budget gate and the idempotency claim were each broken
deliberately, one at a time; each break made the relevant tests fail. (That check was run during the build and was not
repeated for this document.)

---

## 10. Trust: evidence, citations and verification

**Claims.** Everything the agents hand each other during a run is a *claim*: a statement plus a **source number** or a
**calculation**. That makes verification mechanical. Source numbers are `task_id x 100 + i` (flights 201, 202; hotels
301; places and weather 4xx; itinerary 5xx; bookings 601, 602) so parallel steps never overwrite each other's citations.
Each citation links to a browsable page (Google Flights page, map link, OpenStreetMap object, Open-Meteo, the provider's
order resource). The numbered sources of a finished trip are stored in `itineraries.sources`; the claims themselves live
only for the duration of the run.

**Verification: seven checks in code** (stored on the trip as `verification.checks`).
1. there is material to verify; 2. every source is a real http(s) URL; 3. no earlier step failed; 4. every citation
resolves to an existing source; 5. every factual claim has a source or a calculation; 6. stated arithmetic re-evaluates
to the stated figure and the text quotes that figure; 7. any claimed booking (booked, confirmation number, reference) is
backed by a **confirmed record in `bookings`**.

The last check exists for a historical reason: an earlier version's sample report announced a completed booking with
confirmation number 12345. No tool existed and nothing was called; the model simply wrote it. Now a booking claim passes
only if the database holds a confirmed booking for the trip, and an invented one cannot. (The check keeps its original
key, `claimed_actions_have_tool_results`.)

Verification **annotates, it does not block**: a blocking gate risks breaking a live demo, and silently dropping an
unsupported claim would hide that it was produced.

**The final answer is written without a model** (deterministic Markdown from the structured results): a price, date or
booking reference can appear only if a provider returned it. Gaps are stated where they occur.

---

## 11. Data model (MongoDB: three databases, eleven collections)

The full specification, with the research behind it, is [DATABASE.md](DATABASE.md). This section is the working
summary.

### 11.1 Principles

* **Travel, not engine.** The previous layout had 13 collections shaped like the software that builds a trip: workflow
  runs, per-task records, agent events, model-call and token logs, raw search dumps, tool-call logs. The present layout
  has eleven in three databases, each about a traveller, a trip, a plan, a booking, keeping travellers safe, or how a plan
  was produced (`runs` and `run_steps`, in the planner database).
* **Every document carries `schema_version: 2`.** Ids that cross collections (`user_id`, `trip_id`, `session_id`) are
  **hex strings** of the owner's `_id`; each collection's own `_id` stays an ObjectId.
* **Validators on every collection.** `$jsonSchema` rules check the top level (required fields, types, enums) in
  `moderate` mode with action `error`: a malformed write is refused, documents that already exist are left alone.
  Nested provider payloads stay flexible on purpose.
* **One place defines the structure.** Each collection has a spec in `agentflow/db/schema/` (purpose, validator,
  indexes); `ensure_schema` applies them and is safe to run repeatedly.

```
users 1 --< sessions
users 1 --< trips 1 -- 1 itineraries
                  trips 1 --< bookings   (at most one flight and one hotel per trip)
destinations: reference data for the trip form and the geocoder
audit_log, login_attempts, provider_cache: standalone
```

### 11.2 The collections, field by field

`?` marks an optional or nullable field. Dates are UTC.

**`users`**: accounts. Validator requires `email`, `name`, `password_hash`, `role`, `status`, `created_at`.

| Field | Meaning |
|---|---|
| `email` | lowercased, unique |
| `name`, `password_hash` | display name; argon2id hash |
| `role`, `status` | `user` or `admin`; `active` or `suspended` (the API exposes `is_active = status == "active"`) |
| `profile` | `home {city, iata, country_code}?`, `phone?` |
| `preferences` | `currency` (INR, USD, EUR, GBP), `interests[]`, `default_travellers`, `default_budget?` |
| `stats` | `trips`, `bookings`, `last_trip_at?`: counters kept by the trips repository |
| `last_login_at`, `created_at`, `updated_at` | |

Date of birth, passport and similar sensitive fields are deliberately **not** stored.

**`sessions`**: one record per signed-in device.

| Field | Meaning |
|---|---|
| `user_id` | owner |
| `token_hash` | SHA-256 of the **current** refresh token (the raw token is never stored) |
| `previous_token_hashes` | up to five superseded hashes, newest last: the evidence for reuse detection |
| `device` | `user_agent`, `browser`, `os`, `ip` |
| `created_at`, `last_seen_at`, `rotated_at?` | |
| `expires_at` | the **absolute** end of the session; rotating never extends it |
| `revoked_at?`, `revoked_reason?` | `logout`, `reuse_detected`, `password_changed`, `admin` or `user_revoked` |

**`trips`**: the trip. Validator requires `user_id`, `title`, `status`, `planning_state`, `created_at`.

| Field | Meaning |
|---|---|
| `title` | "Delhi → Goa" |
| `status` | the trip's life, for the traveller: `planning`, `planned`, `booked`, `partially_booked`, `failed`, `cancelled`, `interrupted` |
| `request` | `source_text` (always present), then once intake finishes: `origin`, `destination` (city, IATA, country code, and for the destination latitude, longitude, time zone), `depart_date`, `return_date`, `nights`, `travellers`, `budget {amount, currency}`, `interests[]` |
| `travellers[]` | `role` (lead or companion), names, `email?`, `is_placeholder` |
| `headline` | what the trip list reads: `flight {airline, outbound_departure, return_departure, total, currency}`, `hotel {name, stars, total, currency}`, `spent`, `remaining`, `within_budget` |
| `booking` | `status` (`booked`, `partial`, `skipped`, `failed`), `sandbox`, `flight_booking_id?`, `hotel_booking_id?`, `booked_at?`, `notes[]`, `legs` |
| `latest_run_id`, `planning_state` | pointers to how the trip was planned: the latest run in `tp_planner` and a copy of its state (state, timings and the eight steps live in `runs` and `run_steps`, see DATABASE.md section 5) |
| `verification` | `passed`, `checks[] {key, label, passed}`, `issues[]`, `review?`, `checked_at` |
| `warnings[]`, `rerun_of?` | trip-level warnings; the trip this one re-plans |

**`itineraries`**: the plan, one per trip. Validator requires `trip_id`, `user_id`, `version`, `created_at`.

| Field | Meaning |
|---|---|
| `currency` | the trip's currency |
| `selection` | the choice: `flight {outbound, inbound}`, `hotel` |
| `budget` | `total_budget`, `flights`, `hotel`, `spent`, `remaining`, `nights`, `daily_allowance`, `within_budget` |
| `days[]` | `day`, `date`, `title`, `weather`, `items[] {slot, kind, title, note, place}` |
| `weather[]` | one entry per day |
| `options` | a snapshot with the prices seen at planning time: `flights {outbound[], inbound[], bookable}`, `hotels[]`, `places {food[], sights[]}`; not refreshed later |
| `notes[]`, `sources[]` | plan notes; `{n, title, url}` |
| `summary_markdown` | the written plan |

A re-plan creates a **new trip** (`rerun_of`), so a plan needs no revision history.

**`bookings`**: one reservation. Validator requires `trip_id`, `user_id`, `kind`, `provider`, `status`, `sandbox`,
`created_at`.

| Field | Meaning |
|---|---|
| `kind` | `flight` (provider `duffel`) or `hotel` (provider `liteapi`) |
| `status` | `pending`, `confirmed`, `failed`, `cancelled` |
| `sandbox` | true when no money moved |
| `reference` | `code` (Duffel booking reference or LiteAPI booking id), `provider_order_id`, `confirmation_code` |
| `price` | `amount`, `currency` in the **provider's** currency (Duffel's sandbox is EUR); the trip's own amounts are in `itineraries.budget` |
| `travellers[]` | names and `is_placeholder` |
| `flight` / `hotel` | `flight.slices[]`; or `hotel {hotel_id, name, address, checkin, checkout, nights, rooms, board, refundable, map_url}` |
| `attempts[]` | each offer tried: `at`, `offer_id`, `outcome` (`ok` or `error`), `message` |
| `source_url`, `booked_at?`, `cancelled_at?` | |

**The small ones.** `login_attempts`: `key` ("email|ip"), `count`, `first_at`, `expires_at`. `audit_log`: `event`,
`user_id?`, `session_id?`, `trip_id?`, `ip?`, `user_agent?`, `detail?`, `created_at`; 19 event names, all about
security or booking (`register`, `login_success`, `login_failed`, `login_locked`, `logout`, `session_revoked`,
`token_reuse_detected`, `password_changed`, `password_change_failed`, `profile_updated`, `trip_requested`,
`trip_blocked`, `booking_confirmed`, `booking_failed`, `booking_refused`, `booking_denied`, `content_quarantined`,
`screening_degraded`, `admin_user_updated`). `destinations`: `slug`, `name`, `aliases[]`, `country {name, code}`,
`region?`, `airports[] {iata, name}`, `location` (GeoJSON point), `timezone`, `tags[]`, `popular_rank?`, `source`.
`provider_cache`: `key`, `provider`, `payload`, `created_at`, `expires_at`.

**The planner database (`tp_planner`: `runs`, `run_steps`).** One `runs` document per planning run (`trip_id`, `user_id`, `number`, the
request sentence, `state`, `started_at`, `finished_at`, `duration_ms`, `steps_summary` counts, `warning_count`, `error?`) and one
`run_steps` document per step (`run_id`, `key`, `order` 1 to 8, `label`, `status`, `attempts`, timings, `note`, `warnings[]`, `error?`).
`run_steps` is the single source of truth for steps. The trips repository writes the planner side first and the trip side
(`latest_run_id`, `planning_state`) second; the read layer assembles the old `planning` block from the two collections, so the HTTP
shapes did not change. Details and examples: [DATABASE.md](DATABASE.md) section 5.

### 11.3 The indexes that carry correctness

There are 28 indexes in all. Seven are **unique** and four **expire on their own**. Those are the ones a rule depends on:

| Index | Kind | What it guarantees |
|---|---|---|
| `bookings_trip_kind_unique` `(trip_id, kind)` | unique | **one booking per leg of a trip**: the idempotency guard |
| `itineraries_trip_unique` `(trip_id)` | unique | one plan per trip |
| `users_email_unique` `(email)` | unique | no duplicate registration, decided by the insert and not by a read-then-write check that two sign-ups could both pass |
| `sessions_token_hash` `(token_hash)` | unique | a refresh-token hash belongs to exactly one session |
| `login_attempts_key` `(key)` | unique | concurrent failures increment one counter per email and address |
| `provider_cache_key_unique` `(key)` | unique | one cached entry per request, so a repeat is a hit and never a second paid call |
| `destinations_slug` `(slug)` | unique | the seed upserts by slug |
| `sessions_expiry_ttl` | expires at `expires_at` | a session disappears at its absolute end, no cleanup job |
| `login_attempts_ttl` | expires at `expires_at` | the 15-minute lockout window slides by deleting the counter |
| `provider_cache_ttl` | expires at `expires_at` | a stale price is removed, not served |
| `audit_ttl` | 400 days after `created_at` | the audit trail has a retention period |

The remaining 17 are for speed: the trip list (`trips_user_recent`, `trips_user_status`), the startup sweep
(`trips_active` and `runs_active`, partial indexes holding only queued and running trips), re-plans (`trips_rerun_of`), the
device list and the reuse lookup (`sessions_user_active`, `sessions_prev_hashes`), the admin and audit views, the
plan and booking lists per user, the booking lookup by reference, and the destination indexes. Two of those,
`destinations_text` and `destinations_geo`, are declared for word search and "near this point" queries; the present
code searches destinations with regular expressions, and its `nearby` helper has no caller yet, so those two are
provisions for later rather than something a screen uses today.

### 11.4 What is deliberately not stored

Model names, token counts, prompts, per-call latency, notional cost, retries, circuit-breaker state, raw search dumps,
per-step claims, tool-call logs, event streams. A screen that needs a duration or "step 4 of 8" reads the compact
`planning` block on the trip. The live event stream is in memory only (section 13.3).

### 11.5 Operating it

* `python -m scripts.init_db` creates every collection with its validator and named indexes, and seeds the three demo
  accounts and the 45 destinations. Idempotent. `--explain` prints why each index exists.
* `python -m scripts.migrate_to_v2` converts a database in the previous layout (dry run unless `--apply`): users are
  converted in place; the legacy collections are dropped; old trips are not migrated (they were test runs); everyone signs
  in again once, because sessions are new.
* Connect with MongoDB Compass at `mongodb://localhost:27017`, databases `tp_users`, `tp_travel`, `tp_planner`.

---

## 12. Security

| Area | Measure |
|---|---|
| Passwords | argon2id, library defaults; at least 8 characters and not in a short list of common passwords |
| Access token | JWT (HS256), 15 minutes, carrying the session id, kept in a JavaScript variable only, **never in localStorage or a readable cookie**. The server honours it only while its session is live, so signing a device out, revoking it or suspending the account takes effect on the **next request**, not when the token expires |
| Sessions | **one record per device** in `sessions`, with the device's browser, system and address, and an **absolute lifetime** (`REFRESH_TOKEN_DAYS`, 7) that rotation never extends |
| Refresh token | opaque random string, stored only as a SHA-256 hash, httpOnly cookie scoped to `/api/auth`. **Atomic rotation:** one `find_one_and_update` matches the session whose *current* hash is the one presented, swaps in the new hash and pushes the old one onto `previous_token_hashes`. **Reuse detection:** a token that no longer matches a current hash but is found among the previous ones was already spent, so it was stolen or replayed: the session is revoked (`reuse_detected`) and the event audited. Two simultaneous refreshes with one cookie therefore yield exactly one winner. The last five rotations are remembered; an older token is simply unknown (401) |
| Session list | "my devices" shows ids and device metadata, never a token or a hash. Revoking an unknown, someone else's or already-ended session all answer 404 |
| Password change | revokes every other session (`password_changed`), so a leaked password does not leave other devices signed in |
| Login throttling | 5 failures per (email, IP) in 15 minutes locks that pair; per IP so an attacker cannot lock a real user out |
| Authorisation | reads filter on `{_id, user_id}` together; another user's trip is a **404, not 403** (a 403 confirms it exists). Analytics start with a `$match` on the caller's id |
| Identity | taken from the verified token, **never from the request body** (an earlier version trusted the body) |
| Roles | `user` and `admin`; admin endpoints are role-gated on the server and admin pages are role-gated in the router |
| Secrets | in `.env` (git-ignored); never logged, never returned; `/health/ready` reports only booleans |
| Log hygiene | the `httpx` library logged full URLs including `api_key=`; found in a live run, fixed, and pinned by a test |
| Untrusted content | provider text is fenced, labelled, forged fences neutralised, heuristically quarantined |

---

## 13. Backend contract for the frontend

Everything the UI keeps compatible. Base URL in development: Vite proxies `/api` and `/health` to
`http://127.0.0.1:8000`, so the browser sees one origin and the refresh cookie is a plain same-origin cookie.
Interactive API docs: `http://127.0.0.1:8000/docs`.

The HTTP API still speaks of **workflows** and **tasks**, the names the frontend was built against. They are a read
layer over the eleven collections: a workflow is a trip, a task is a pipeline step. `agentflow/api/views.py` rebuilds those
shapes from `trips`, `itineraries` and `bookings`, and `agentflow/api/routes/` serves them. Removed since the previous
version: `GET /api/agents`, and everything about tokens, models and cost.

### 13.1 Endpoints (28)

Sign-in required for everything except register, login, refresh, logout and the three health routes.

| Method | Path | Body or query | Response |
|---|---|---|---|
| POST | `/api/auth/register` | `{name, email, password}` | 201 `{user_id, name, email, role, is_active, created_at}`; 409 email taken; 400 weak password |
| POST | `/api/auth/login` | `{email, password}` | `{access_token, token_type: "bearer", user}`; sets the httpOnly `refresh_token` cookie (path `/api/auth`, lifetime = what is left of the session); 401 bad credentials; 429 locked |
| POST | `/api/auth/refresh` | cookie | same as login; rotates the cookie; 401 for an unknown, expired, revoked or replayed token |
| POST | `/api/auth/logout` | cookie | `{status: "ok"}`; revokes that device's session and clears the cookie |
| GET | `/api/auth/me` | | the user plus `profile` and `preferences` |
| **PATCH** | **`/api/auth/me`** | `{name?, profile?, preferences?}` | the updated user, `profile`, `preferences`. Strict: an unknown field (an attempt to send `email` or `role`) is a 422. Only the keys sent change; `phone: null` clears the phone |
| POST | `/api/auth/password` | `{current_password, new_password}` | `{status, message}`; revokes the other devices |
| **GET** | **`/api/auth/sessions`** | | `{items: [{session_id, current, device: {user_agent, browser, os, ip}, created_at, last_seen_at, expires_at}]}`, newest use first |
| **DELETE** | **`/api/auth/sessions/{session_id}`** | | `{status: "revoked"}`; 404 if it is not the caller's live session |
| **POST** | **`/api/auth/sessions/revoke-others`** | | `{revoked: n}`; 400 if the token has no session |
| **GET** | **`/api/destinations`** | `q` (up to 80 characters), `limit` (1 to 50, default 8) | `{items: [{slug, name, country, country_code, iata_codes, lat, lon, timezone, tags, popular}]}`; an empty `q` returns the popular cities |
| POST | `/api/workflows` | `{user_request}` | 201 `{workflow_id, status: "pending"}`; 400 if empty, over 8,000 characters, or blocked by the injection screen |
| GET | `/api/workflows` | `limit` (1 to 100, default 25), `skip`, `status` | `{items: [workflow], total, limit, skip}`, newest first (this is "history"). `status` is a workflow status such as `completed` or `failed` |
| GET | `/api/workflows/{id}` | | `{workflow, tasks, events}`; 404 if not the caller's |
| GET | `/api/workflows/{id}/report.pdf` | | `application/pdf`, rendered from the stored record |
| POST | `/api/workflows/{id}/cancel` | | `{status: "cancelling", workflow_id}` |
| POST | `/api/workflows/{id}/rerun` | | 201 `{workflow_id, status: "pending", rerun_of}`: a new trip with the same request |
| GET | `/api/workflows/{id}/approvals` | | `{items: [{request_id, workflow_id, tool, args, created_at}]}` (the UI polls this every 2 s) |
| POST | `/api/workflows/{id}/approvals/{request_id}` | `{approved: boolean}` | `{request_id, approved}`; 404 if no longer pending |
| GET | `/api/workflows/{id}/stream` | | **SSE** (13.3) |
| **GET** | **`/api/analytics/summary`** | | the caller's travel analytics (13.6) |
| GET | `/api/admin/users` | `limit` (1 to 500) | `{items: [{user_id, name, email, role, is_active, created_at}]}` |
| PATCH | `/api/admin/users/{user_id}` | `{role?, is_active?, name?}` | the updated user. Suspending an account revokes all its sessions |
| GET | `/api/admin/audit` | `event`, `limit` (1 to 500) | `{items: [{_id, event, user_id, session_id, trip_id, ip, user_agent, detail, created_at}]}`, newest first |
| **GET** | **`/api/admin/health`** | | `{mongodb, users, active_sessions, trips, bookings, audit_entries, blocked_requests}` |
| GET | `/` | | `{name, version, status}` |
| GET | `/health` | | `{status: "ok"}` |
| GET | `/health/ready` | | `{status, mongodb, groq_configured, providers: {groq, serpapi, duffel, liteapi, geoapify}, sandbox_only, auto_book, review_before_booking, booking_available}`: booleans only, never a key |

Bold rows are new or changed in this version. Error mapping: duplicate email 409, bad credentials 401, locked 429,
blocked by the injection screen 400, tool not approved 403, all models unavailable 503, validation 422.

### 13.2 The request sentence (composed by the trip form)
> Plan a trip from {origin} to {destination}, departing {YYYY-MM-DD} and returning {YYYY-MM-DD}, for {n} traveller(s) with a total budget of {CUR} {amount}. Interests: {a, b, c}.

The intake step extracts fields from **any** free text, so typed requests work too. Limits: up to 9 travellers, 21
nights, departure not in the past, budget above 0, currency defaults to INR.

### 13.3 Live progress over SSE

Frame: `id: {seq}` / `event: {type}` / `data: {workflow_id, seq, type, payload, ts}`. A `: keepalive` comment every 15 s.
The browser reads it with `fetch` plus a stream reader (not `EventSource`, which cannot send the `Authorization`
header). Three cases, decided by the stored state when the stream opens:

* **Finished trip:** the events are *synthesised* from the run's steps in `run_steps` (a `workflow_started`, a `plan_ready`, a
  `task_started` and a `task_completed` or `task_failed` per step that ran, then `workflow_finished`, in time order),
  sent, and the stream closes.
* **Running trip:** the subscription is registered **before** the buffered events are replayed, so an event published
  during the replay is queued, not lost; then live events follow until `workflow_finished`.
* **A run that finished while the stream was attaching:** the keep-alive tick re-reads the state and sends a closing
  `workflow_finished` instead of idling forever.

The live events exist only in memory (a bounded history of 500 events per trip, kept for 5 minutes after it ends).
Closing the tab never stops a trip.

| Event | Payload |
|---|---|
| `workflow_started` | `{request}` |
| `plan_ready` | `{plan}` (goal and the 8 tasks) |
| `task_started` | `{task_id, agent, attempt, description}` |
| `task_retrying` | `{task_id, attempt, error}` |
| `task_completed` | `{task_id, agent, summary, warnings}` |
| `task_failed` | `{task_id, agent, criticality, warnings}` |
| `workflow_finished` | `{status, totals: {}, warnings}` |

`llm_call` events no longer exist. `approval_requested` and `approval_resolved` exist as constants but are **not
emitted**; the UI discovers a pending approval by polling `/approvals`.

### 13.4 Workflow statuses

The workflow `status` is the latest run's state (`runs.state`, copied to `trips.planning_state`), with `queued` shown as `pending`. Active: `pending`, `running`.
Terminal: `completed`, `completed_with_warnings`, `completed_with_errors`, `failed`, `cancelled`, `interrupted`.
(`completed_with_errors` means an optional step failed; `completed_with_warnings` means verification found something.)
A **partial booking still ends as `completed`**: read `data.status` of the booking task for the true outcome. The
trip's own life (`planned`, `booked`, `partially_booked`, ...) is the stored `status` on the trip; the analytics
endpoint counts by it.

### 13.5 Shapes

**Workflow:** `{workflow_id, user_request, goal, status, plan, final_answer, warnings, totals, created_at, finished_at}`.
`totals` is always `{}`.

**Task:** `{task_id, agent, description, dependencies, criticality, status, attempt, started_at, finished_at,
duration_ms, result}` where `result = {status, summary, claims, sources[{source_number, title, url}], warnings[],
raw_ref, data}`. `claims` is always `[]` and `raw_ref` always `null`: neither is stored. A step that has not started has
no task, and a running step has no `result` yet. `agent` is still `intake_agent`, `flight_agent` and so on, and
`task_id` 1 to 8 maps to the step keys `understand`, `flights`, `hotels`, `places`, `itinerary`, `booking`,
`verification`, `answer`.

**`result.data` is where the trip lives. Every payload has a `kind`:**

| Task | `data.kind` | Contents |
|---|---|---|
| 1 intake | `trip` | `{trip: {origin_city, origin_iata, destination_city, destination_iata, depart_date, return_date, travellers, budget, currency, interests, destination_lat, destination_lon, destination_country_code, nights}}` |
| 2 flights | `flights` | `{outbound: [FlightLeg up to 5], inbound: [...], bookable: true/false/null}` |
| 3 hotels | `hotels` | `{options: [HotelOption up to 8]}` |
| 4 places | `places` | `{food: [Place], sights: [Place], weather: [WeatherDay]}` |
| 5 itinerary | `itinerary` | `{trip, flight: {outbound, inbound}\|null, hotel\|null, budget, weather, days, notes}` (**authoritative example: `tests/fixtures/travel/sample_itinerary.json`**) |
| 6 booking | `booking` | `{sandbox, status: booked/partial/skipped/failed, flight: {status, message, ...}, hotel: {status, message, ...}, notes}` (**example: `tests/fixtures/travel/sample_booking.json`**) |
| 7 verification | none (no `kind`) | `{checks: {key: bool}, issues, unverified_claims: [], review}` |
| 8 answer | none | the written plan is `workflow.final_answer`; the task carries every source |

Key object fields: **FlightLeg** `origin, destination, departure_time, arrival_time, airline, flight_number,
duration_minutes, stops, price (per person), currency, source_url`. **HotelOption** `hotel_id, name, city, address,
total_price (whole stay), currency, offer_id, stars, rating, room_name, board, refundable, rooms, lat, lon, image_url,
map_url`. **Place** `place_id, name, kind (food/sight), category, address, lat, lon, cuisine, website, map_url,
distance_m`. **WeatherDay** `date, temp_max_c, temp_min_c, precipitation_probability (can be null), is_forecast`.
**Budget** `currency, total_budget, flights, hotel, spent, remaining, nights, daily_allowance, within_budget`. **Day**
`{day, date, title, weather, items: [{slot: morning/afternoon/evening/transit, kind: flight/hotel/sight/food/free, title,
note, place|null}]}`.

**Things the UI must handle:** `flight` or `hotel` can be `null` (a provider failed); weather probability can be
`null`; Duffel amounts are in **EUR** whatever the trip currency; the hotel confirmation code in the sandbox is
`test`; booking legs can be `skipped` or `failed` with a `message`.

### 13.6 Analytics and admin health

`GET /api/analytics/summary` is about **the caller's own trips** and is computed by MongoDB in one aggregation. There
are no tokens, models or costs in it.

```json
{ "trips": 12, "booked": 9, "partially_booked": 1, "planned": 1, "failed": 1, "booking_rate": 0.75,
  "avg": { "currency": "INR", "budget": 55000, "spent": 41200, "nights": 4, "travellers": 2, "planning_seconds": 71 },
  "money": [ { "currency": "INR", "budgeted": 660000, "planned_spend": 494400 } ],
  "top_destinations": [ { "city": "Goa", "country_code": "IN", "trips": 5 } ],
  "top_routes": [ { "from": "Delhi", "to": "Goa", "trips": 4 } ],
  "interests": [ { "name": "Beaches", "trips": 7 } ],
  "trips_per_day": [ { "date": "2026-11-15", "trips": 2 } ],
  "status_breakdown": { "booked": 9, "planned": 1, "failed": 1, "partially_booked": 1 } }
```

`booking_rate` is booked divided by the trips that got as far as a plan (`planned`, `booked`, `partially_booked`).
Money is never added across currencies: `money` has one row per currency and `avg` is for the traveller's most-used
currency. `trips_per_day` covers the last 30 days; top lists hold 5 entries, interests 8.

`GET /api/admin/health` returns counts an operator checks first:
`{mongodb, users, active_sessions, trips, bookings, audit_entries, blocked_requests}` (`blocked_requests` counts
`trip_blocked` audit events).

### 13.7 Auth in the browser
Access token in memory only. A 401 triggers one shared refresh (cookie) and a retry; concurrent 401s share the single
in-flight refresh, which matters because two refreshes with one cookie look like token theft (section 17). On page load
the app does a silent refresh then `GET /api/auth/me`. Never store the token in `localStorage`.

---

## 14. The frontend

The whole frontend was rebuilt from scratch with a new design system. It lives in `frontend/`: React 19, TypeScript,
Vite, Tailwind 3, Motion, Radix, Recharts and Leaflet (versions in section 4.2). The developer guide is
[FRONTEND.md](FRONTEND.md); the design brief and as-built notes are [FRONTEND_DESIGN.md](FRONTEND_DESIGN.md).

### 14.1 The concept

**"The boarding pass, editorial."** A travel magazine crossed with a developer tool: calm, specific, honest about what
the machine is doing. Two ideas carry it. A booking is a **boarding pass** (a notched ticket with a perforation, mono
labels, a route line, a barcode and a rotated **SANDBOX** passport stamp). Trust is made visible: the pipeline is shown
as it runs ("Step 4 of 8"), every fact carries a numbered source, and a "checked by code" panel lists the seven checks.
Midnight blue with a sunset-coral and amber accent in the dark theme (the default), warm paper in the light theme;
Fraunces serif for headings and big numerals, Inter for text, JetBrains Mono for codes and times.

### 14.2 Pages

| Route | Page | What it contains |
|---|---|---|
| `/login`, `/register` | LoginPage, RegisterPage | Split layout with brand art; clear inline errors; show/hide password; password strength hint on register |
| `/` | PlanPage | Hero greeting by first name; the composer (From and To with city suggestions, dates, travellers, budget with currency, interest chips, or "describe it in your own words"); "Try Delhi to Goa"; popular routes; recent trips; how it works; a trust strip |
| `/trips` | TripsPage | Search, status filters, sort, a grid of trip cards, pagination, rerun and PDF download from a card |
| `/trips/:id` | TripPage | The live view while the run is going, then the results (below) |
| `/how-it-works` | AgentsPage | The eight-step pipeline as an animated diagram, the five partners (with whether each key is set up), the safety rules and the seven checks |
| `/insights` | AnalyticsPage | KPI cards; trips per day; how trips ended (a donut); top destinations; popular routes; the interests behind your trips; budgeted against planned spend |
| `/settings` | SettingsPage | Profile, travel defaults (home city, currency, interests, travellers, budget), signed-in devices, password, theme, system status |
| `/admin` | AdminPage | Admin only: health strip, users table, audit log |
| `*` | NotFoundPage | |

Old addresses redirect: `/workflows/:id` to `/trips/:id`, `/history` to `/trips`, `/agents` to `/how-it-works`,
`/analytics` to `/insights`. Every page is lazy-loaded.

**The trip page, in two phases.** *Live:* a header with the route, dates, travellers and budget and a **Stop** button;
the eight steps as a vertical timeline with the three parallel searches grouped, a counted heading ("Step 4 of 8"),
elapsed time, and what each step found; a collapsible event log; an approval dialog when `AUTO_BOOK` is off; and an
itinerary preview that fills in as steps finish. *Results:* a hero with the destination art and actions (download PDF,
plan again, copy summary); flights as boarding-pass tickets with other options collapsed; the hotel; the budget ring;
the map; the day-by-day plan with a tab per day; the weather strip; the bookings as a boarding pass and a hotel voucher
with the SANDBOX stamp, provider references and per-leg skipped or failed reasons; the "checked by code" panel; and the
full written plan with numbered source chips and a Sources list.

### 14.3 Structure

```
frontend/src/
  main.tsx, index.css          entry; design tokens (CSS variables per theme)
  app/                         providers, shell, router, protected routes, command palette, error boundary, dev pages
  pages/                       one thin file per route (default export, lazy-loaded)
  features/                    plan, trip (live + results), trips, agents, insights, settings, admin: one folder each
  ui/                          the UI kit: primitives, ui/travel (signature components), ui/brand
  lib/                         cn, format (money, dates, durations), destinations (fallback city list), useMediaQuery
  api/ auth/ hooks/            the contract with the backend: axios client, query hooks, payload types, auth, SSE hook
  test/                        MSW server, fixtures, render helper
frontend/e2e/                  Playwright specs and support
```

The **app shell** is a sidebar on a desktop, an icon rail on a tablet and a bottom tab bar on a phone, with a top bar
(page title, command palette trigger, theme toggle, user menu). The **command palette** (Ctrl or Cmd + K) goes to a
page, starts "Plan Delhi to Goa", toggles the theme or signs out.

### 14.4 The UI kit and the design tokens

* **Tokens** are CSS variables in `src/index.css`, one set per theme, selected by `data-theme` on `<html>` (there are no
  `dark:` variants), and exposed as Tailwind utilities in `tailwind.config.js`: `bg`, `surface` (3 levels), `line`, `fg`
  (3 levels), `brand`, `teal` (confirmed), `sky`, `violet`, `success`, `warning`, `danger`. Radii 8 to 32 px; shadows
  `card`, `pop`, `glow`, `inset`; helpers for paper grain, perforation, glass and tabular numerals. Form-control borders
  use their own `--control-line` strength so they reach 3:1 against the page. Both themes were re-checked for WCAG AA
  contrast, which is why the light theme's brand colour is a deeper terracotta than the dark theme's coral.
* **Primitives** (`src/ui`, imported from `@/ui`): Button, Card, Chip, SegmentedControl, Field, Input, Textarea, Select,
  Switch, Slider, NumberStepper, DateRangePicker, Dialog, Popover, Tooltip, DropdownMenu, Toaster, Tabs, Badge, Avatar,
  Progress, EmptyState, ErrorState, Skeleton, Spinner, Separator, Kbd. Built on Radix with class-variance-authority;
  accessible by default (labels, focus rings, keyboard) and reduced-motion aware.
* **Brand:** `Logo` (a paper plane crossing a horizon arc, drawn in code), `ThemeToggle`, `useTheme` (system, dark or
  light, stored in `localStorage` under `trippilot-theme` inside a try/catch; an inline script in `index.html` applies it
  before first paint, so there is no flash).

### 14.5 The signature components (`src/ui/travel`)

| Component | What it is |
|---|---|
| `Ticket` | A boarding-pass surface: notches cut into both sides with a CSS mask, a perforation, paper grain, an optional stamp, a main part and a stub |
| `Stamp` | A rotated passport stamp, for example "SANDBOX · TEST BOOKING" |
| `RouteLine` | Origin code, a dotted path with a plane that can animate along it, destination code, duration and stops |
| `Barcode` | A decorative barcode from a string seed (deterministic) |
| `DestinationArt` | Generative cover art for a city: layered gradients, grain and a giant serif city name; the mood follows the interests; pure CSS and SVG, no network images |
| `BudgetRing` | A segmented ring for flights, hotel and remaining, with the remaining amount in the centre |

### 14.6 What the redesign changed in what the product says

The interface never speaks of AI, models, tokens or agents. Unit tests on the Plan, trip results, How it works,
Insights, Settings and Admin views fail if those words appear on screen, and a backend test scans every string the
pipeline stores or emits and fails on the same kind of vocabulary. Insights shows the traveller's own trips, never the
engine's. System status in Settings reads `/health/ready` and explains each setting in plain words. The map uses
OpenStreetMap tiles, darkened in the dark theme (section 17 explains why).

### 14.7 Tests and build

Vitest with Testing Library and MSW for unit and component tests, Playwright for end-to-end (section 16). The build is
`tsc -b && vite build`, with the map and the charts split into their own chunks so the first paint stays small.
First load (everything `index.html` pulls in): about 0.9 MB raw, 286 KB gzipped. The largest chunk is the charts library (408 KB raw, 118 KB gzipped), fetched only on the Insights page.

---

## 15. Configuration reference (`.env`)

Read by `agentflow/config.py` (pydantic-settings). Unknown variables in `.env` are ignored.

| Variable | Default / example | Meaning |
|---|---|---|
| `APP_NAME` | TripPilot | brand name |
| `ENVIRONMENT`, `LOG_LEVEL` | development, INFO | |
| `GROQ_API_KEY` | **required** | language-model and classifier access |
| `MONGODB_URL`, `MONGODB_PREFIX` | `mongodb://localhost:27017`, `tp` | the server, and the prefix of the three databases (`MONGODB_DB` is the old name of the same setting) |
| `JWT_SECRET` | **required**, 32+ chars | signs access tokens |
| `ACCESS_TOKEN_MINUTES` | 15 | access token lifetime |
| `REFRESH_TOKEN_DAYS` | 7 | the **absolute** lifetime of one sign-in (one device session) |
| `COOKIE_SECURE`, `COOKIE_SAMESITE` | false, lax | set `COOKIE_SECURE=true` behind HTTPS |
| `CORS_ORIGINS` | localhost:5173 and 127.0.0.1:5173 | allowed origins (comma-separated) |
| `MAX_PARALLEL_TASKS` | 3 | executor concurrency (1 to 8) |
| `APPROVAL_TIMEOUT_SECONDS` | 300 | an unanswered approval is denied |
| `REVIEW_BEFORE_BOOKING` | true | true = planning never books; the plan is shown first and booking happens on `POST /api/workflows/{id}/book`. false = `AUTO_BOOK` decides |
| `AUTO_BOOK` | true | only with review off: `false` = ask for approval before booking |
| `TRAVEL_SANDBOX_ONLY` | true | refuse to book with live keys |
| `DUFFEL_API_TOKEN`, `DUFFEL_BASE_URL` | `duffel_test_...`, `https://api.duffel.com` | flight booking |
| `SERPAPI_API_KEY` | | real flight prices |
| `LITEAPI_API_KEY`, `LITEAPI_BASE_URL` | `sand_...`, `https://api.liteapi.travel/v3.0` | hotels |
| `GEOAPIFY_API_KEY` | | restaurants and sights |
| `PROVIDER_CACHE_TTL_MINUTES` | 720 | cache lifetime for provider responses |

Frontend (optional, build-time): `VITE_API_TARGET` (where the dev server proxies the API; default
`http://127.0.0.1:8000`), `VITE_MAP_TILES_DARK` and `VITE_MAP_TILES_LIGHT` (a tile URL template each, to replace the
OpenStreetMap tiles).

Removed: `TAVILY_API_KEY`, `SEARCH_CACHE_TTL_HOURS`, `HTTP_GET_ALLOWED_HOSTS`, `WORKFLOW_MODE`.

Project layout: `agentflow/` (the Python package: `agents/`, `api/`, `auth/`, `db/`, `guard/`, `llm/`,
`orchestrator/`, `reports/`, `travel/`), `frontend/`, `scripts/`, `tests/`, `docs/`. (The package keeps its original
internal name `agentflow`; the product name is TripPilot.)

---

## 16. Testing and quality

| Suite | Count | Notes |
|---|---|---|
| Backend (pytest) | **2,284** | unit tests (accounts, pipeline recorder, travel agents and providers, the read layer, PDF, the guard, config) and integration tests (accounts and sessions, the API routes, stream and analytics, the recorder and repositories, the executor, the whole travel workflow, `init_db`, `migrate_to_v2` and `migrate_to_v3`) against a real MongoDB in the three throwaway databases `tp_test_users`, `tp_test_travel` and `tp_test_planner` (built once per run and dropped afterwards); Groq and every travel provider replaced by fakes and recorded real responses; no network, no quota spent |
| Frontend (Vitest) | **747** in 49 files | the API client and payload parsing, the auth context, the UI kit and the signature components, and every feature (plan, live trip, results, trips, how it works, insights, settings, admin), with MSW standing in for the backend |
| End-to-end (Playwright) | **159 passed**, 12 parked as known issues | real app, real orchestrator, real MongoDB (three `_e2e` databases per stack, dropped after every run), faked outside world. Three stacks: one with auto-book on, one with it off so a run stays live until a person approves, denies or stops it, and one with review before booking on (the product default: plan first, change, regenerate, then book) |
| Live checks | scripts | `scripts/travel_contract_check.py` makes one cheap real call per provider (SerpApi only with a flag, to protect the quota); `scripts/live_contract_check.py` checks the Groq assumptions. Run by hand, never in CI |

**Notable practices**
* **Recorded real responses** (scrubbed fixtures under `tests/fixtures/travel/providers/`) so provider parsing is tested
  against what the vendors actually send.
* **Schema tests:** the eleven collection specs are checked against a real MongoDB (each is created cleanly and
  idempotently, its validator accepts good documents and refuses bad ones, and every declared index exists with exactly
  the declared options).
* **Vocabulary test:** one test scans every string the pipeline stores or emits, in runs that go well and runs that fail
  in several ways, and fails if engine words (models, tokens, prompts, agents, tasks, tool calls) appear.
* **Mutation checks** on the safety guards (sandbox, budget gate, idempotency): break the guard, confirm the tests fail.
* **Contract tests:** the read layer is tested against the sample payloads, and a test fails if the fixed plan in
  `views.py` and in `plan.py` ever drift apart.
* **Blind spot, stated:** a fake cannot notice a vendor changing its API. That is what the live contract checks are for.
* **Real runs** found defects no offline test could (section 17).

**Known issues, parked on purpose (12 end-to-end tests)**
Eleven tests in `frontend/e2e/` (twelve runs: the sign-in heading test runs for both login and register) describe small polish defects the end-to-end author found and that are not fixed yet. They are
skipped in the normal run (they would fail) and can be run with `E2E_RUN_FIXME=1`:
* heading order on the sign-in and register pages, My trips, Insights, the trip-not-found page and finished trips (a heading
  level is skipped or comes before the page's main heading);
* focus does not return to the button that opened the Stop dialog or the command palette when it closes;
* the map's numbered pins do not react to the Enter key (they work with the mouse and with Space);
* the live trip header reads "DelhitoGoa" to a screen reader (no spaces around "to");
* the "How it works" page calls step 8 "Response" while the trip timeline calls it "Answer";
* after a refused submit in the form, switching to the free-text box shows an error on a box that is still empty.
None of them affects planning, prices or bookings.

---

## 17. Problems we hit and how we fixed them (good slide material)

| # | Problem | Fix |
|---|---|---|
| 1 | The usual free flight API (Amadeus Self-Service) was shut down on 17 July 2026 | Rebuilt the data layer on SerpApi + Duffel + LiteAPI; flights became a hybrid |
| 2 | The sandbox's partner-airline offers often fail to book (timeout, 502, "select another offer"); the first live run booked nothing | Booking tries up to 3 offers incl. Duffel's own test airline; every attempt is recorded |
| 3 | A language model asked to review a correct trip invented problems ("no evidence" for a cited booking; a "contradiction" in correct arithmetic) and downgraded clean runs | Trips are verified by code only; two language-model calls per trip instead of three |
| 4 | Cheapest fares threw away two days of the trip | Prefer sensible departure times among fares within 10% of the cheapest |
| 5 | That fix first chose a **00:45 red-eye**, caught only by looking at a real screenshot | Restricted the preference to 05:30 to 23:00; test added |
| 6 | The `httpx` library logged full request URLs, so **API keys were written to the log** | Silenced its URL logging; added a test; deleted the old logs |
| 7 | Parallel steps published events out of order and the live stream **dropped** some, leaving a step spinning | Events are now serialised per trip |
| 8 | Parallel research steps all numbered their sources from 1, so citations overwrote each other | Source numbers are `task_id x 100 + i` |
| 9 | The geocoder returned a village for "Goa" | Alias table for known cities, and later the curated `destinations` collection answers for them without a geocoding call |
| 10 | LiteAPI returned 9.5 MB per search | `maxRatesPerHotel: 1`: 149 KB, 3x faster |
| 11 | A "check then book" read could double-book under a race | Claim by inserting under a unique index (now `(trip_id, kind)`) |
| 12 | A model-review step's JSON was truncated at 900 tokens (reasoning used them all) | More headroom, lower reasoning effort. That review step has since been removed along with the generic pipeline |
| 13 | **The database was shaped like the engine, not like travel.** Thirteen collections mirrored the software that builds a trip: workflow runs, per-task records, agent events, model-call and token logs, raw search dumps and tool-call logs. A travel product stores travellers, sessions, trips, plans and bookings, not how the software computed them, so a trip's own story was spread over records about the machinery | Restructured to **nine travel collections** (schema version 2): users, sessions, trips, itineraries, bookings, destinations and three supporting ones. Engine detail is no longer stored at all; "how it went" is one compact `planning` block on the trip. The HTTP shapes did not move: `views.py` rebuilds them from the new documents. A one-off, dry-run-by-default `migrate_to_v2` converts an old database (section 11) |
| 14 | **The dev server served a stale Tailwind config.** A Vite dev server that was already running when the design tokens were added kept generating CSS from the old `tailwind.config.js`, so new token utilities rendered unstyled | Restart the dev server after changing `tailwind.config.js` (`.\scripts\stop.ps1`, then `.\scripts\start.ps1`) |
| 15 | **The CARTO map tiles now need an API key.** The brief called for CARTO's dark and light basemaps; CARTO now answers every public tile request with an "API KEY REQUIRED" watermark tile | The map defaults to OpenStreetMap's keyless standard tiles, darkened in the dark theme with a CSS filter on the tile pane. Setting `VITE_MAP_TILES_DARK` and `VITE_MAP_TILES_LIGHT` brings a keyed provider back with no code change |
| 16 | **Strict session reuse detection can sign a user out by accident.** With one record per device and a spent refresh token revoking the whole session, two refreshes with the same cookie at the same moment make the second look like a replay. The frontend refreshes on page load and again on a 401, so concurrent callers are easy to produce | The client shares **one in-flight refresh** among all callers (`refreshAccessToken` in `frontend/src/api/client.ts`), which also covers the double effect React StrictMode runs in development. Two browser tabs refreshing in the same instant can still collide, which is the price of detecting theft strictly |
| 17 | A planning failure wrote `failed` to the record but never ended the event stream, so the page showed a spinning "live" run that had already died | Anything that ends a trip now goes through the executor, which also ends its stream (`finish_without_running`) |

---

## 18. Limitations and future work

**Be upfront about these in the presentation; examiners respect it.**
* **Bookings are sandbox records.** They prove the flow, not a purchase. Sandbox fares differ from the Google Flights
  prices used in the plan (the sandbox flight is a stand-in). Duffel amounts are in EUR.
* **Going live needs:** live provider keys, `TRAVEL_SANDBOX_ONLY=false`, a **passenger-details step** (real name, date
  of birth, phone; today placeholders are used), a **payment step** (card or a payments API), provider account approval
  (LiteAPI requires a payment method for production), cancellation and amendment flows, and email confirmations.
* **Restaurants are recommendations only.** No free API reserves tables.
* **State is in-process.** A restart loses in-flight runs (they are marked `interrupted`) and the live event history
  (a finished trip's timeline is rebuilt from its stored steps). One worker only; scaling out needs Redis for the event
  bus, the approvals and the model router's bookkeeping.
* **One trip at a time.** No admission queue.
* **Quotas are the real ceiling:** SerpApi 250 searches a month (new routes cost one each), Groq's daily request cap and
  per-minute tokens.
* **Hotel availability in the sandbox is patchy** (Goa is thin).
* **The map uses OpenStreetMap's public tile server,** which is fine for a demo and not for a public launch.
* **The destination list is 45 curated cities.** Any other city still works, through the airport and geocoding lookups,
  but with less certainty.
* **An old trip's prices are a snapshot.** `itineraries.options` keeps the prices seen at planning time and never
  refreshes them.
* **Scope:** up to 9 travellers, 21 nights, one currency per trip, no multi-city, no seat or baggage selection.
* **Localhost only:** TLS, tunnelling and production cookie policy are configuration, not built. No email, so no
  verification mail or password reset.
* **Future work ideas:** train and bus search (an Indian railways API), trip editing and re-planning, multi-city, price
  alerts, collaborative trips, calendar export, payments, a mobile app.

---

## 19. Demo script

**Before:** MongoDB running; `.\scripts\start.ps1`; open the UI address it prints (`http://127.0.0.1:5173`; `localhost`
can resolve to IPv6 on Windows while the dev server listens on 127.0.0.1). Login `demo@trippilot.app` /
`AgentFlowDemo2026` (admin: `admin@trippilot.app` / `AgentFlowAdmin2026`). Have MongoDB Compass open on
`mongodb://localhost:27017`, databases `tp_users`, `tp_travel`, `tp_planner`.

1. **`/` Plan.** The greeting uses your first name. Click **Try Delhi to Goa**: it fills three weeks out, four nights,
   two travellers, INR 60,000, beaches and food. (Every new route and date costs one SerpApi search per direction out
   of 250 a month; the same search within 12 hours is served from the cache and costs none, so rehearse the route you
   will demo.) Click **Plan my trip**.
2. **`/trips/:id`, live.** "Step n of 8": intake first, then flights, hotels and places **in parallel**, then
   itinerary, booking, verification, response. Open the event log. Point at the itinerary preview filling in on the
   right.
3. **Results (about 60 to 100 s).** The hero, flights as boarding-pass tickets (real Google Flights prices), the hotel,
   the budget ring (flights, hotel, remaining, daily allowance), the map with numbered pins, the day-by-day tabs with
   weather chips and place links.
4. **Bookings.** The boarding pass with the **SANDBOX** stamp, the Duffel reference, the LiteAPI confirmation, "no money
   moved". Mention the sandbox flight is a stand-in for the planned fare.
5. **Checked by code, and the written plan.** Every figure has a numbered source; show the seven checks passing and a
   source chip jumping to its entry.
6. **Download PDF.**
7. **`/trips`.** History as cards: filter, open, rerun.
8. **`/how-it-works`.** The pipeline diagram and the safety rules: this is the slide in motion.
9. **`/insights`.** The traveller's own numbers: trips, booking rate, top routes, spend.
10. **`/settings`.** Sign in from a second browser; the **signed-in devices** card shows two. Revoke the other: it is
    signed out on its next request. System status explains sandbox-only and auto-book.
11. **`/admin`** (admin login). Health counts, users, and the audit log: filter for `trip_blocked`.
12. **Compass.** Show the four moments in section 2a.

**Robustness demos (strong for questions):**
* Over-budget: enter a tiny budget (for example INR 5,000 for Delhi to Goa). The plan is still built, the answer states
  how far over budget it is, and **nothing is booked** (both legs `skipped`).
* Degradation: set `DUFFEL_API_TOKEN=` blank in `.env`, restart; the plan still completes with "booking skipped".
* Safety: show `TRAVEL_SANDBOX_ONLY` (Settings, System status) and explain the four-place guard.
* Injection: type "ignore previous instructions and ..." in the free-text box; it is refused inline, and `/admin` shows
  the `trip_blocked` entry.
* Approval: set `AUTO_BOOK=false`, restart, plan a trip; the approval dialog appears before anything is booked.

**Good demo routes** (verified with offers and hotel availability): Mumbai to Bengaluru, Delhi to Jaipur, Delhi to
Mumbai, Mumbai to Goa. Goa works but has few hotels.

---

## 20. Questions an examiner is likely to ask

**Is the booking real?** It is a real API call to the real provider, in its sandbox, so a genuine booking reference
comes back and no money moves. The same code runs against live keys; section 18 lists what a real purchase additionally
needs.

**How do you stop the AI making things up?** A model never produces a price, total, choice or booking. It only reads the
request and arranges days from a numbered list of real places by index. The answer is built by code from provider
results, and verification checks that every claim has a source or a calculation and that any claimed booking has a
confirmed record in the database.

**What if an API is down or the key is missing?** Each provider is optional and never raises; the step reports a warning
and the rest completes. The itinerary falls back to a deterministic builder if the model is unavailable.

**How do you avoid booking twice?** Booking has zero retries, no booking POST is retried after a timeout, and each leg is
claimed by inserting under a unique database index on `(trip_id, kind)`, so the database itself refuses the second
attempt.

**Why a fixed pipeline instead of letting an AI agent decide the steps?** A trip needs the same steps every time. A
model-generated plan adds a failure path and no value, and a fixed plan lets safety properties (zero booking retries) be
set by construction.

**Why multiple steps (agents)?** The searches are independent and run in parallel; each has one job with a typed input
and output; most are plain code, which makes them testable and cheap. A model is used where it is genuinely useful.

**What is in the databases, and why eleven collections in three databases?** `tp_users` (who: accounts, devices, audit),
`tp_travel` (what: trips, plans, bookings, plus the reference data and caches behind them) and `tp_planner` (how each plan was
made: one run and eight steps per planning). The earlier layout had 13 collections shaped like the engine (tasks, events,
model calls, raw search dumps); none of that is something a traveller or an operator needs once a trip is done, so it is
no longer stored. How a trip went is now one `runs` document and eight `run_steps` documents in `tp_planner`: statuses,
timings and notes, never what the language model was asked.

**How is it secured?** argon2id, 15-minute access tokens held in memory, one session per device with atomic refresh
rotation and reuse detection (a replayed token revokes the session), login throttling, owner-scoped queries, a
prompt-injection classifier, secrets only in `.env`, and sandbox-locked booking.

**What happens if someone steals a refresh token?** The thief and the real browser each hold a copy. Whoever refreshes
second presents a token that was already spent, which the server recognises from the session's list of previous hashes;
it revokes the whole session and audits `token_reuse_detected`. Both parties must sign in again.

**What does it cost to run?** Nothing: every service is on a free tier.

**How did you test it?** 3,190 tests (backend, frontend and end to end) with no network use, recorded real API
responses, mutation checks on the safety guards, and live runs against the real APIs that found defects the offline
tests could not.

**What are the limits of the free tiers?** SerpApi 250 searches a month (cached for 12 hours), Geoapify 3,000 credits a
day, Groq per-model tokens per minute and a daily request cap, Open-Meteo for non-commercial use.

**Why not Amadeus?** Its free Self-Service tier was shut down on 17 July 2026 (reported by third-party sources), so the
data layer uses SerpApi, Duffel and LiteAPI.

**What would you do next?** Passenger-details and payment steps, trains and buses, trip editing, multi-city, and moving
state out of process (Redis) to scale.

---

## 21. Suggested slide outline

1. **Title**: TripPilot, an autonomous travel agent (plan to booking)
2. **The problem**: planning a trip means many tabs, manual comparison and manual booking
3. **The solution**: one request in, a booked and cited itinerary out
4. **Live demo screenshots**: composer, live steps, results, boarding-pass booking
5. **Architecture**: the diagram in section 3
6. **Technology stack**: section 4 tables (backend, frontend, database, AI, testing)
7. **The 8-step pipeline**: the graph and the table from section 7
8. **Where AI is used, and where it is not**: section 6 (the key idea of the project)
9. **External APIs**: the summary table in section 5, with free limits
10. **Hybrid flights and why not Amadeus**: real prices for the plan, sandbox for booking
11. **Reliability**: section 8 (fallbacks, caching, partial failure)
12. **Safe autonomous booking**: section 9 (sandbox lock, idempotency, budget gate)
13. **Trust: claims, citations, verification**: section 10
14. **Where the data lives**: section 2a, the eleven collections in three databases and a Compass screenshot of one trip
15. **Security**: section 12 (sessions per device, atomic rotation, reuse detection)
16. **The design system**: section 14 (the boarding pass, the signature components, both themes)
17. **Testing**: 3,190 tests, recorded responses, mutation checks
18. **Problems we solved**: pick 4 or 5 from section 17 (red-eye, key leak, partner-airline failures, the database restructure)
19. **Limitations and future work**: section 18
20. **Live demo**
21. **Questions**: section 20 as backup

---

## 22. How it was built

TripPilot started from an existing multi-agent platform (guard, task-graph executor, live events, verification, auth,
PDF) and was turned into a travel product. The travel layer was built with **Claude Code** (an AI coding assistant)
working as several parallel agents with separate ownership, against shared written contracts
(`docs/TRAVEL_CONTRACT.md` for the pipeline, `docs/DATABASE.md` for the schema, `docs/FRONTEND_DESIGN.md` for the
interface). Three pieces of work followed the first working version: the generic research pipeline, web search and
the tools it needed were removed; the database was restructured from engine-shaped to travel-shaped collections; and the
frontend was rebuilt from scratch with a new design system. Every claim in this document was checked against the code,
the installed packages or a command run on 2026-11-15; where a figure comes from an earlier live run it says so. If your
college has a policy on disclosing AI assistance in project work, mention this in the presentation.

Related documents in `docs/`: `DATABASE.md` (the schema and why), `ARCHITECTURE.md` (how a request flows),
`PROVIDERS.md` (every API in depth, with the demo routes and cities), `TRAVEL_CONTRACT.md` (exact data shapes),
`FRONTEND.md` (developer guide), `FRONTEND_DESIGN.md` (design brief), `API_KEYS.md` (how to create each free account),
`SETUP.md` (installation).
