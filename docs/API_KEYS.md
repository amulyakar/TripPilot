# API keys: how to get each one (all free)

TripPilot runs on free tiers. **Only the Groq key is required** (with `JWT_SECRET`, which you generate yourself). Every
other key is optional: leave it empty and that provider is skipped with a warning in the run, and the rest of the trip
is still planned.

Put each key in `.env` (copied from `.env.example`). `.env` is gitignored. Never paste a key into code, a doc, an issue
or a chat. If one leaks, revoke it at the vendor and create another.

Vendors rearrange their dashboards, so the menu names below are a guide; the variable names, key prefixes and limits
are what the code relies on.

## At a glance

| Service | Variable | Required? | Free limit | What degrades without it |
|---|---|---|---|---|
| Groq | `GROQ_API_KEY` | **Yes** | Free tier: per-model token-per-minute limits and a daily request cap | The app will not start |
| SerpApi | `SERPAPI_API_KEY` | No | **250 searches/month**, 50/hour | No real flight prices, so the plan has no flights and nothing to book |
| Duffel | `DUFFEL_API_TOKEN` | No | Test mode is free | Flights are priced but never booked; the route is not checked for bookability |
| LiteAPI | `LITEAPI_API_KEY` | No | Sandbox key is free | No hotel options and no hotel booking |
| Geoapify | `GEOAPIFY_API_KEY` | No | 3,000 credits/day, 5 requests/second | No restaurants or sights; days have only the flight and hotel items |
| Open-Meteo | none | n/a | Free, no key | No weather. A city that is not in the built-in destination list cannot be located either, so its hotels and places are skipped |

The map on the trip page uses OpenStreetMap's standard tiles, which need no key and no account. There is no web search
in TripPilot, so there is no search key.

`GET /health/ready` shows which of these the running server sees as configured (booleans only, never the values), and
`booking_available`.

The most useful single optional key is **SerpApi** (without it there are no flights), then **LiteAPI** (hotels), then
**Geoapify** (the content of the days). To *book* anything you need **both** Duffel and LiteAPI.

---

## Groq (required)

Runs the trip intake, the itinerary arrangement and the prompt-injection screen on the request.

1. Go to <https://console.groq.com> and sign up.
2. Open **API Keys** (<https://console.groq.com/keys>) and create a key. It starts with `gsk_`.
3. Put it in `.env`: `GROQ_API_KEY=gsk_...`

Limits: the free tier has a daily request cap and a tokens-per-minute limit **per model**. The application spreads calls
across three text models and fails over to the next when one is rate limited or failing (see
[ARCHITECTURE.md](ARCHITECTURE.md), "The model router"), but it cannot create quota. Each trip makes up to three calls:
one screen of the request, one intake and one itinerary arrangement. Nothing else uses a model.

## SerpApi: Google Flights prices (optional)

The only source of real fares. 250 searches a month on the free plan, which is tight, so responses are cached in MongoDB
for `PROVIDER_CACHE_TTL_MINUTES` (default 12 hours): the same route and dates cost one search, not one per run. Each trip
searches both directions.

1. Sign up at <https://serpapi.com/users/sign_up>.
2. Sign in and open your account page; your **API key** is shown there.
3. Put it in `.env`: `SERPAPI_API_KEY=...`

Free plan: 250 searches per month, 50 per hour. Check your remaining quota on the SerpApi dashboard before a demo.

## Duffel: flight booking, test mode (optional)

Books the chosen flights in Duffel's **test mode**, a sandbox with a fictional airline ("Duffel Airways"). No payment, no
real ticket.

1. Sign up at <https://duffel.com> (the dashboard sign-up takes about a minute).
2. In the dashboard navigation click **More**, then **Developers**, then **Access tokens**.
3. Create a **test** access token. Test tokens start with `duffel_test_`.
4. Put it in `.env`: `DUFFEL_API_TOKEN=duffel_test_...`
   Leave `DUFFEL_BASE_URL=https://api.duffel.com`; the token decides test or live mode.

Do not use a live token (`duffel_live_...`). With `TRAVEL_SANDBOX_ONLY=true` (the default) the booking agent refuses to
book unless the token starts with `duffel_test_`, and the provider also checks that the order Duffel returns has
`live_mode == false`.

Sandbox fares are not real fares: the plan's flight price comes from Google Flights, and the booked amount comes from
Duffel's test offer (priced in EUR), so they differ. The booking section of the answer says so.

## LiteAPI: hotel search and booking, sandbox (optional)

LiteAPI (by Nuitee) provides hotel rates and bookings. Use the **sandbox** key: no real reservation is made.

1. Create an account at <https://www.liteapi.travel> and sign in to the dashboard.
2. Find your API keys in the dashboard and copy the **sandbox** key. Sandbox keys start with `sand_`.
3. Put it in `.env`: `LITEAPI_API_KEY=sand_...`
   Leave `LITEAPI_BASE_URL=https://api.liteapi.travel/v3.0`.

Do not use a production key. With `TRAVEL_SANDBOX_ONLY=true` the booking agent refuses unless the key looks like a
sandbox key (`sand_` or `sandbox_` prefix). If the vendor changes its sandbox key format, update
`agentflow/travel/guards.py` deliberately; do not turn the guard off.

## Geoapify: restaurants and sights (optional)

1. Sign up at <https://myprojects.geoapify.com> (the free plan needs no credit card).
2. Create a project; its **API key** is shown in the project.
3. Put it in `.env`: `GEOAPIFY_API_KEY=...`

Free plan: 3,000 credits per day and up to 5 requests per second, commercial use allowed with attribution. Places link
to OpenStreetMap, whose data Geoapify serves. TripPilot uses Geoapify for places only; its map tiles are not used.

## Open-Meteo (nothing to do)

Geocoding and weather. No account, no key. Free for non-commercial use; see <https://open-meteo.com/en/terms>.

## OpenStreetMap map tiles (nothing to do)

The itinerary map loads OpenStreetMap's standard tiles with no key. That is fine for a demo. For a public deployment, use
a tile provider with its own key and set `VITE_MAP_TILES_DARK` and `VITE_MAP_TILES_LIGHT` for the frontend build (see
[SETUP.md](SETUP.md), section 5).

---

## Checking it worked

1. Start the app (`.\scripts\start.ps1`; it prints a warning for each empty optional key).
2. `curl http://127.0.0.1:8000/health/ready`: the `providers` object should show `true` for each key you set
   (`groq`, `serpapi`, `duffel`, `liteapi`, `geoapify`), and `booking_available` should be `true` once both Duffel and
   LiteAPI hold sandbox keys. The same facts are on the **How it works** and **Settings** pages in the app.
3. Plan a trip. Each step of the run shows a warning that names any provider that was skipped or failed.

To test a key without spending quota on the real pipeline, use the vendors' own consoles or docs; do not loop a real
provider from a script. `python -m scripts.travel_contract_check` makes one cheap call per travel provider and books
nothing (SerpApi only with `--include-serpapi`).

## Free tiers change

These limits were current when this was written (November 2026). Vendors change them. If a provider starts returning
errors, check its dashboard first; the run will show the provider's message as a warning.
