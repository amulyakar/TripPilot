# TripPilot provider notes

Everything here was observed against the live APIs on 2026-11-15 with the keys in `.env`
(sandbox keys for Duffel and LiteAPI), not copied from vendor docs. Code lives in
`agentflow/travel/providers/`; the Protocols and return shapes are in `providers/base.py`
and `docs/TRAVEL_CONTRACT.md` section 7.

| Provider | Class | Auth | Free-plan limits | Cached |
|---|---|---|---|---|
| Open-Meteo | `OpenMeteoGeo`, `OpenMeteoWeather` | none | free for non-commercial use (their terms: about 10,000 calls/day) | no |
| Geoapify | `GeoapifyPlaces` | `apiKey` query parameter | 3,000 credits/day, about 5 requests/second | no |
| SerpApi | `SerpApiFlights` | `api_key` query parameter | **250 searches/month** | **yes, Mongo `provider_cache`** |
| Duffel | `DuffelFlights` | `Authorization: Bearer duffel_test_...` | sandbox is free; limits are advertised in `ratelimit-*` headers | no |
| LiteAPI | `LiteApiHotels` | `X-API-Key: sand_...` | sandbox is free; 5 requests/second | no |

Shared behaviour (`providers/_http.py`): 15 s timeout (longer where a vendor is slow: SerpApi 30 s,
LiteAPI rates 40 s, Duffel offers/orders 60 s), one retry with a short backoff on a timeout, a 5xx or
a 429, and **no** retry of a booking POST after a timeout or 5xx, because the order may already exist
and a retry would book twice (a 429 or a refused connection is retried: nothing was processed).
Nothing raises; every failure is `ProviderResponse(ok=False, warnings=[...])`. Keys are never logged,
never put in a warning, and never stored (a unit test asserts this for the cache document).

**Known cities skip the lookups.** The intake step reads the 45 curated cities from the `destinations` collection
(by name, alias, slug or airport code) before it calls a provider, and takes their coordinates, country, time zone and
primary airport from there. That data was verified against Open-Meteo geocoding and Duffel place suggestions when it
was seeded (`python -m scripts.seed_destinations --verify` repeats the check). The geocoder, the airport lookup and the
alias tables described below therefore only run for a city that is not in the collection.

**No web search and no map tiles from these providers.** TripPilot makes no web-search calls. The trip map uses
OpenStreetMap's standard tiles, not Geoapify's.

---

## Attribution (must appear wherever the data is shown)

* Weather data by [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0).
* **Places by Geoapify / OpenStreetMap contributors.** Place data is (c) OpenStreetMap contributors,
  Open Database License. `Place.map_url` links to the OpenStreetMap object page for this reason.
* Flight prices: Google Flights through SerpApi. Cite `FlightLeg.source_url` (the Google Flights page).
* Hotels and sandbox flights: LiteAPI (Nuitee) and Duffel sandbox data. Not real inventory.
* Map tiles: &copy; OpenStreetMap contributors (the map shows this attribution itself). If a keyed tile provider such
  as CARTO is configured through `VITE_MAP_TILES_DARK` and `VITE_MAP_TILES_LIGHT`, its attribution is added too.

---

## Open-Meteo

* Geocoding `GET https://geocoding-api.open-meteo.com/v1/search?name=&count=10&language=en&format=json[&countryCode=IN]`
* Forecast `GET https://api.open-meteo.com/v1/forecast` (today to today + 15 days)
* Archive `GET https://archive-api.open-meteo.com/v1/archive`

Behaviour:

* Dates inside the forecast window return `WeatherDay(is_forecast=True)` with `precipitation_probability_max`.
* Dates beyond it are answered from the archive **for the same calendar dates one year earlier**,
  returned dated as the trip's days with `is_forecast=False`. The archive reports rainfall in mm, not a
  probability, so `precipitation_probability` is `None` there (the sample itinerary shows a number; the
  provider does not invent one). A range straddling the horizon is split per day (two calls).
* Response times 0.2 to 1 s.

Quirks observed (the geocoder indexes villages, not regions):

| You type | The geocoder returns first | What the client does |
|---|---|---|
| `Goa` | villages named Goa in Rajasthan, Himachal, the Philippines | aliased to **Panjim, admin1 Goa** (15.4957, 73.8262) |
| `Panaji` | a village in Gujarat | aliased to Panjim, Goa |
| `Bangalore` | a suburb in Pakistan | aliased to Bengaluru |
| `Manali` | a Tamil Nadu suburb (population 35k) ranks above the hill station | aliased with admin1 Himachal Pradesh |
| `Goa, India` | nothing at all | text after the first comma is dropped |
| `Delhi` | Delhi IN (11M) before Delhi US | highest population wins |

Alias table: `_ALIASES` in `openmeteo.py` (goa, panaji, bangalore, bombay, calcutta, madras, gurgaon,
pondicherry, manali, shimla, ooty, kochi, cochin). It is the fallback for cities outside the `destinations` collection
(which carries its own `aliases` per city). Add a row when a demo city resolves to the wrong place.

---

## Geoapify Places

`GET https://api.geoapify.com/v2/places?categories=&filter=circle:lon,lat,radius&bias=proximity:lon,lat&limit=&apiKey=`

* Food (`kind="food"`): `catering.restaurant,catering.cafe` (plus `catering.fast_food` for "street food").
* Sights (`kind="sight"`): one request per matched interest group (at most 4), merged by interleaving so
  a dense category (bars, shops) cannot crowd out the rest, then sorted nearest-first. No interests, or none
  that map: the default `tourism.sights,tourism.attraction`. The default group is also used to top up when the
  interests find fewer than `limit_sights`.
* Returns one flat `list[Place]`; callers split on `kind`.
* Unnamed features (13 of 20 in one sample) are dropped; duplicates are removed by id and by
  (normalised name, category), because Geoapify lists some venues twice (`restaurant` and `restaurant.seafood`).
* `distance` is only present because `bias=proximity` is sent; it falls back to a haversine distance.
* Requests are spaced 0.22 s apart (the free plan allows about 5/s); a typical `nearby` makes 2 to 5 requests.

Interest mapping (`INTEREST_CATEGORIES` in `geoapify.py`; matched on whole words or stems, so "seafood" is not
"sea" and "comfort" is not "fort"). Every category string below was checked against the live API, which answers
HTTP 400 `Category "x" is not supported` for an unknown one. A unit test pins the set so a typo cannot slip in.

| Interest keyword | Categories |
|---|---|
| beach, seaside, coast, island | `beach` |
| history, heritage | `heritage`, `tourism.sights.fort`, `.castle`, `.ruines`, `.archaeological_site` |
| fort | `tourism.sights.fort`, `tourism.sights.castle` |
| museum, culture, art | `entertainment.museum`, `entertainment.culture`, `tourism.attraction.artwork` |
| nature, park, hike, wildlife, lake | `leisure.park`, `natural.water`, `natural.forest`, `natural.mountain`, `national_park` |
| view, scenic | `tourism.attraction.viewpoint` |
| shopping, market, souvenir | `commercial.shopping_mall`, `commercial.marketplace`, `commercial.gift_and_souvenir` |
| nightlife, club, bar | `catering.bar`, `catering.pub`, `adult.nightclub` |
| temple, religion, church, mosque, pilgrimage | `religion.place_of_worship` |
| adventure, sport, water | `activity`, `sport`, `entertainment.water_park`, `entertainment.theme_park` |
| family, kids, theme park | `entertainment.theme_park`, `entertainment.water_park`, `leisure.park` |

Categories that look plausible but **do not exist**: `entertainment.nightclub` (use `adult.nightclub`),
`natural.beach` (use `beach`), `sport.water_sports`, `sport.diving`, `sport.climbing`, `leisure.marina`.

Quirk: in a city centre the default sight group is dominated by murals, statues and memorials
(`tourism.attraction.artwork`). Pass interests (beaches, history...) for better sights.

---

## SerpApi Google Flights

`GET https://serpapi.com/search.json?engine=google_flights&type=2&adults=1&departure_id=DEL&arrival_id=GOI&outbound_date=YYYY-MM-DD&currency=INR&hl=en&gl=in`

* `type=2` is one-way and `adults=1`, so `price` is per person for one direction. A round trip is two
  searches (outbound and inbound) and the caller multiplies by the party size.
* The response has `best_flights` and `other_flights`. Up to 5 `FlightLeg`s are kept: Google's own
  "best" picks first, topped up with the cheapest others, then ordered cheapest-first.
* A listed flight can have **no `price`** (seen on Air India Express IX 1196): it is skipped.
* Connecting itineraries live in `other_flights`; `stops = segments - 1`, `flight_number` joins the segments
  (`6E 912 + 6E 885`), origin/destination are the first departure and last arrival, not the layover.
* Times arrive as `2026-12-20 17:10` and are normalised to local ISO `2026-12-20T17:10`.
* `source_url` is `search_metadata.google_flights_url` (a browsable Google Flights page).
* One search takes about 6.5 s. `gl` (market) is derived from the currency (INR -> in, USD -> us ...).

Quota protection:

* Every successful response is cached in Mongo `provider_cache` under
  `serpapi:google_flights:{FROM}:{TO}:{date}:{CUR}:v1` for `PROVIDER_CACHE_TTL_MINUTES` (default 720 = 12 h).
  A repeat of the same query makes **zero HTTP calls**, also after a restart (the cache is in Mongo).
* What is cached is a trimmed copy (no booking tokens, logos or thumbnails), and never the key.
* Google's "hasn't returned any results" answer is cached for 30 minutes so the flights task's retry cannot
  spend a second search. Auth errors, quota errors, 5xx and timeouts are **not** cached.
* `scripts/travel_contract_check.py` skips SerpApi unless `--include-serpapi`.
* Searches used building this client: **1** (DEL -> GOI, 2026-12-20, INR). Everything else ran on the recording.

Demo routes: any route Google Flights serves. The recording is DEL -> GOI (10 results, 4 "best", cheapest
9,765 INR on IndiGo; typical range 6,400 to 11,000).

---

## Duffel (sandbox)

* `GET /places/suggestions?query=` resolves an airport.
* `POST /air/offer_requests?return_offers=true` searches (1 or 2 slices, adults, `cabin_class=economy`).
* `POST /air/orders` books (`type: instant`, `payments: [{type: balance, currency, amount}]`).
* Headers on every call: `Authorization: Bearer <token>`, `Duffel-Version: v2`, `Content-Type: application/json`,
  `Accept: application/json`.

What the sandbox actually does:

* **Every route tried returns offers, in EUR**, regardless of the route's country. Offers come from real
  carrier names (British Airways, American Airlines, Air India, Gulf Air...) with fake inventory, plus the
  test airline **Duffel Airways (ZZ)** on most routes. Prices are not real fares: the plan's flight prices
  come from SerpApi in INR; the sandbox order is in EUR.
* A search returns 40 to 180 offers. `find_offers` normalises up to 30, cheapest first (the booking agent picks the
  one closest to the fare the user saw, which is rarely the cheapest).
* An offer lives 30 minutes (`expires_at`). `payment_required_by` is 3 days out but `instant` orders pay at once.
* Booking with balance payment succeeds and returns `live_mode: false` and a six-letter `booking_reference`.
* Every sandbox passenger needs `title, gender, given_name, family_name, born_on, email, phone_number`
  (E.164). A blank phone gives 422 `validation_required` per passenger.
* Error envelope: `{"errors": [{"type", "title", "message", "code", "source": {"pointer"}}], "meta": {...}}`.
  Seen: 422 `payment_amount_does_not_match_order_amount` ("Field 'payments' must match the order total amount"),
  422 `not_found` on `selected_offers` (unknown or gone offer), 422 `invalid_date`, 422
  `destination_must_be_different_from_origin`, 422 `invalid_iata_code`, 401 `access_token_not_found`.
* Offer expiry (`offer_no_longer_available`, `offer_expired`, `price_changed`, or `not_found` on the offer) triggers
  **one** re-search for the same itinerary (same carrier, flight numbers, departure) and one retry, only when the new
  offer costs at most 5% more; otherwise nothing is booked and the warning says why.
* Rate limit: advertised in the `ratelimit-*` response headers (`/places/suggestions` showed a limit of 4000;
  `ratelimit-remaining` on `/air/offer_requests` dropped to 29 after a handful of calls, so keep searches modest).
  A 429 is retried once, honouring `Retry-After`.

Guards (`create_order`): refuses with `ok=False` and a "Sandbox guard" warning when
`TRAVEL_SANDBOX_ONLY` is on and the token does not start with `duffel_test_` (no network call is made);
after booking it checks `live_mode` is false and sets `ProviderResponse.sandbox`. An order that comes back
`live_mode: true` is returned with `ok=False, sandbox=False` and a loud warning rather than as a sandbox success.

Airport lookup quirks (the lookup ranks by text, not importance):

| Query | Naive first hit | Client result |
|---|---|---|
| `Goa` | GOA, Genoa (Italy) | **GOI** (city name matches) |
| `GOA` (capitals = a code) | GOA | GOA, Genoa |
| `Bengaluru` | nothing (Duffel indexes "Bangalore") | BLR, via alias |
| `Kochi` | KCZ, Kochi Japan | COK, via alias `cochin` |
| `Delhi`, `New Delhi` | DEL | DEL |
| `Mumbai` | NMI (Navi Mumbai) is also listed | BOM (exact city name) |

### Demo routes (one-way, 1 adult, 2026-12-20; offers returned, cheapest, search time)

| Route | Offers | Cheapest | Time |
|---|---|---|---|
| DEL -> GOI (Delhi to Goa) | 45 | 81 EUR | 1.0 s |
| DEL -> BOM (Delhi to Mumbai) | 105 | 68 EUR | 0.9 s |
| BOM -> BLR (Mumbai to Bengaluru) | 80 | 58 EUR | 1.1 s |
| BLR -> GOI | 41 | 47 EUR | 0.8 s |
| DEL -> BLR | 96 | 87 EUR | 2.4 s |
| DEL -> JAI (Jaipur) | 44 | 38 EUR | 0.7 s |
| BOM -> GOI | 41 | 45 EUR | 1.9 s |
| DEL -> CDG (Paris) | 159 | 250 EUR | 2.6 s |
| DEL -> DXB (Dubai) | 56 | 110 EUR | 0.7 s |

Round trips work too (DEL <-> GOI with 2 passengers returned 180 offers and booked). Full sandbox
round trip verified: offer search, order with the offer's exact total, `live_mode: false`.

---

## LiteAPI (sandbox key `sand_...`)

Base `https://api.liteapi.travel/v3.0`; header `X-API-Key`. Docs moved to <https://docs.nuitee.com/>.

Search:

1. `GET /data/hotels?countryCode=IN&cityName=Goa&limit=200&offset=0` returns hotel ids with static data
   (name, address, stars, rating, lat/lon, `main_photo`, `thumbnail`) and `total`.
2. `POST /hotels/rates` with `{hotelIds, occupancies: [{adults}], currency, guestNationality, checkin, checkout,
   timeout: 12, maxRatesPerHotel: 1}`.

Facts established by experiment:

* **`maxRatesPerHotel: 1` matters enormously.** Without it a 50-hotel Mumbai search returned 9.5 MB (65 room/board
  combinations per hotel) in 9 s; with it 149 KB in 3 s. The single rate returned is the cheapest (checked on 12 hotels).
* **INR works** as `currency` and the prices come back in INR.
* **Sandbox availability is patchy per hotel.** Goa: 9 of 273 listed hotels have a rate; Delhi (city name "Delhi"): 1
  of 16, while "New Delhi" has 4,316 listed and about 43% rated. A 200-id request can also come back
  `no availability found` for the whole batch while the same ids in batches of 50 to 100 succeed (Bangkok), so the client
  rates 50 ids per request, two requests in parallel, and pages `/data/hotels` (up to 2 pages = 400 ids) until it has
  `max(2 x limit, 12)` hotels with a rate or a 45 s budget is spent.
* **"No availability" is HTTP 200** with `{"error": {"code": 2001, "message": "no availability found"}}`. Past dates give
  the same. Unknown city: HTTP 200 with `{"data": [], "total": 0}`. Bad key: 401 `{"error": {"code": 401, "message": "unauthorized"}}`.
  Bad offer id: 400 code 4002 `invalid offerId`.
* Price: `offerRetailRate.amount` is the whole stay, all rooms (this is what the sandbox charged: 7,164.83 INR matched the
  prebook price and the booking price). `suggestedSellingPrice` is higher and is not used.
* Rooms: two adults per room; 3 adults searches `[{adults: 2}, {adults: 1}]` and `HotelOption.rooms = 2`.
* Rates are slow in big cities (Dubai took 11 s); the client allows 40 s per rates call.
* Cities with the same name under two spellings are retried: Delhi / New Delhi, Bengaluru / Bangalore, Panaji / Goa.

Booking:

* `POST /rates/prebook {offerId, usePaymentSdk: false}` -> `data.prebookId`, `price`, `currency`,
  `priceDifferencePercent`, `cancellationChanged`, `boardChanged`, `paymentTypes: [NUITEE_PAY, ACC_CREDIT_CARD, WALLET]`.
* `POST /rates/book` body (this is the **working sandbox payment method**):

  ```json
  {"holder": {"firstName": "..", "lastName": "..", "email": ".."},
   "payment": {"method": "ACC_CREDIT_CARD"},
   "prebookId": "<from prebook>",
   "guests": [{"occupancyNumber": 1, "firstName": "..", "lastName": "..", "email": ".."}],
   "clientReference": "trippilot-<prebookId>"}
  ```

  `ACC_CREDIT_CARD` works because every sandbox key carries a hidden test card: no card data is sent. The response is
  `{"data": {"bookingId", "status": "CONFIRMED", "hotelConfirmationCode": "test", "hotel": {...}, "checkin", "checkout",
  "price", "currency"...}, "sandbox": true}`. The sandbox confirmation code is literally `"test"`.
* **One guest entry per room** (its lead guest). Two entries sharing `occupancyNumber: 1` are rejected with 400 code 4002
  `invalid occupancy number`; one entry succeeds.
* `GET /bookings/{id}` returns the booking with `sandbox: 1` and `paymentStatus: succeeded`.
* `clientReference` is derived from the prebook id, so sending the same prebook twice books it once.
* If prebook answers 2001 (the rate expired) the client searches that hotel again once and books the current rate if it
  costs at most 5% more. A prebook price more than 5% above the quoted price, or in another currency, is refused
  before booking. A changed board or cancellation policy is a warning.
* Guard: `book` refuses (`ok=False`, "Sandbox guard", no network call) when `TRAVEL_SANDBOX_ONLY` is on and the key
  does not start with `sand_` or `sandbox_`. A response with `sandbox: false` while sandbox-only is on is returned as
  `ok=False, sandbox=False` with a loud warning.

### Demo cities (2026-12-20 to 2026-12-24, 2 adults, INR, limit 8)

| City (country) | Hotels with a rate / listed (sampled) | Cheapest | Search time |
|---|---|---|---|
| Goa (IN) | 9 / 273 | 7,165 | 3.9 s |
| Mumbai (IN) | 87 / 200 | 10,575 | 5.1 s |
| Bengaluru (IN) | 45 / 200 | 5,946 | 6.3 s |
| Delhi (IN) | 1 / 16, then New Delhi 86 / 200 | 4,264 | 2.3 s (+5 s for the second spelling) |
| New Delhi (IN) | 86 / 200 | 5,378 | 5.4 s |
| Jaipur (IN) | 63 / 200 | 9,535 | 7.1 s |
| Udaipur (IN) | 51 / 200 | 7,313 | 3.8 s |
| Chennai (IN) | 82 / 200 | 6,413 | 6.0 s |
| Kolkata (IN) | 50 / 200 | 5,245 | 2.5 s |
| Kochi (IN) | 18 / 98 | 6,168 | 2.3 s |
| Manali (IN) | 37 / 200 | 6,650 | 2.3 s |
| Paris (FR) | 94 / 200 | 28,432 | 6.8 s |
| Dubai (AE) | 93 / 200 | 16,105 | 11.2 s |
| London (GB) | 95 / 200 | 38,258 | 7.9 s |
| Singapore (SG) | 97 / 200 | 59,381 | 5.4 s |
| Bangkok (TH) | 98 / 200 | 16,308 | 5.0 s |

All of them returned real availability and the full flow was booked on Goa (Baga Beachway, GuestHouse, `CONFIRMED`).
Goa is the thinnest: only 9 hotels, and past the cheapest five the sandbox offers whole villas at 180,000 to 370,000 INR
for four nights, so a modest budget has few good Goa options. Mumbai and Bengaluru are the safest hotel demos.

---

## Running the checks

```
.\.venv\Scripts\python.exe -m pytest tests/unit/travel -q -k providers     # offline, on recorded fixtures
.\.venv\Scripts\python.exe -m scripts.travel_contract_check                # one cheap live call per provider
.\.venv\Scripts\python.exe -m scripts.travel_contract_check --include-serpapi   # also 1 SerpApi search (cached)
```

Fixtures are real responses recorded on 2026-11-15 under `tests/fixtures/travel/providers/`, scrubbed (API keys,
Duffel `client_key`, SerpApi result URLs, booking tokens removed) and trimmed. A unit test cannot notice a vendor
renaming a field; the contract check can.
