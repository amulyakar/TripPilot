"""One cheap live call per travel provider: do the real APIs still look the way
`agentflow/travel/providers/*` expects?

Run manually; never in CI. The default test suite is offline on recorded
fixtures, which keeps it fast and free but cannot notice a vendor changing a
field name or retiring a key.

    python -m scripts.travel_contract_check                    # no SerpApi
    python -m scripts.travel_contract_check --include-serpapi  # spends 1 search

SerpApi is OFF by default: the free plan allows 250 searches a month. With the
flag the search goes through the Mongo cache, so a repeat run is free.

Every line is OK, FAIL or SKIP. The exit code is non-zero if any check FAILED.
Nothing here books anything.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date, timedelta

from agentflow.config import get_settings
from agentflow.travel.providers import close_travel_providers, default_travel_providers

_results: list[tuple[str, str, str]] = []


def record(name: str, status: str, detail: str = "") -> None:
    _results.append((name, status, detail))
    print(f"{status:<4}  {name}" + (f"  -  {detail}" if detail else ""))


def ok(name: str, detail: str = "") -> None:
    record(name, "OK", detail)


def fail(name: str, detail: str) -> None:
    record(name, "FAIL", detail)


def skip(name: str, detail: str) -> None:
    record(name, "SKIP", detail)


def _warn_text(resp) -> str:
    return "; ".join(resp.warnings) or "no detail"


async def check_open_meteo(providers) -> None:
    geo = await providers.geo.geocode("Mumbai", "IN")
    if geo.ok and geo.data and geo.data["country_code"] == "IN":
        ok("open-meteo geocoding", f"Mumbai -> {geo.data['lat']:.2f}, {geo.data['lon']:.2f}")
        lat, lon = geo.data["lat"], geo.data["lon"]
    else:
        fail("open-meteo geocoding", _warn_text(geo))
        lat, lon = 19.07, 72.88

    start = date.today() + timedelta(days=1)
    wx = await providers.weather.daily(lat, lon, start.isoformat(), (start + timedelta(days=2)).isoformat())
    if wx.ok and wx.data and all(d.is_forecast for d in wx.data):
        first = wx.data[0]
        ok("open-meteo forecast", f"{len(wx.data)} days, {first.date} {first.temp_min_c}-{first.temp_max_c} C")
    else:
        fail("open-meteo forecast", _warn_text(wx))

    far = date.today() + timedelta(days=60)
    typical = await providers.weather.daily(lat, lon, far.isoformat(), (far + timedelta(days=1)).isoformat())
    if typical.ok and typical.data and not any(d.is_forecast for d in typical.data):
        ok("open-meteo archive (typical weather)", f"{len(typical.data)} days, is_forecast=False")
    else:
        fail("open-meteo archive (typical weather)", _warn_text(typical))


async def check_geoapify(providers) -> None:
    if not providers.places.available():
        skip("geoapify places", "GEOAPIFY_API_KEY is blank")
        return
    resp = await providers.places.nearby(15.4957, 73.8262, ["beaches"], limit_food=3, limit_sights=3)
    if resp.ok and resp.data:
        kinds = sorted({p.kind for p in resp.data})
        ok("geoapify places", f"{len(resp.data)} places, kinds {kinds}")
    else:
        fail("geoapify places", _warn_text(resp))


async def check_duffel(providers) -> None:
    if not providers.flight_booking.available():
        skip("duffel", "DUFFEL_API_TOKEN is blank")
        return
    airport = await providers.flight_booking.resolve_airport("Delhi")
    if airport.ok and airport.data and airport.data["iata"] == "DEL":
        ok("duffel airport lookup", f"Delhi -> {airport.data['iata']}")
    else:
        fail("duffel airport lookup", _warn_text(airport))

    depart = date.today() + timedelta(days=35)
    offers = await providers.flight_booking.find_offers("DEL", "BOM", depart.isoformat(), None, 1)
    if offers.ok and offers.data and offers.data[0]["offer_id"].startswith("off_"):
        best = offers.data[0]
        ok(
            "duffel offers (DEL->BOM)",
            f"{offers.raw['offers_returned']} offers, cheapest {best['total_amount']} {best['currency']} "
            f"({best['owner']}), sandbox={offers.sandbox}",
        )
    else:
        fail("duffel offers (DEL->BOM)", _warn_text(offers))


async def check_liteapi(providers) -> None:
    if not providers.hotels.available():
        skip("liteapi hotels", "LITEAPI_API_KEY is blank")
        return
    checkin = date.today() + timedelta(days=35)
    resp = await providers.hotels.search(
        "Mumbai", "IN", checkin.isoformat(), (checkin + timedelta(days=2)).isoformat(), 2, "INR", limit=3
    )
    if resp.ok and resp.data and resp.data[0].offer_id:
        cheapest = resp.data[0]
        ok(
            "liteapi hotels (Mumbai)",
            f"{len(resp.data)} options, cheapest {cheapest.total_price:.0f} {cheapest.currency} "
            f"({cheapest.name}), sandbox={resp.sandbox}",
        )
    else:
        fail("liteapi hotels (Mumbai)", _warn_text(resp))


async def check_serpapi(providers, include: bool) -> None:
    if not include:
        skip("serpapi flights", "off by default (250 searches/month); pass --include-serpapi")
        return
    if not providers.flight_search.available():
        skip("serpapi flights", "SERPAPI_API_KEY is blank")
        return
    depart = date.today() + timedelta(days=35)
    resp = await providers.flight_search.search("DEL", "GOI", depart.isoformat(), "INR")
    if resp.ok and resp.data:
        best = resp.data[0]
        ok(
            "serpapi flights (DEL->GOI)",
            f"{len(resp.data)} legs, cheapest {best.price:.0f} {best.currency} ({best.airline}), "
            f"from_cache={resp.from_cache}",
        )
    else:
        fail("serpapi flights (DEL->GOI)", _warn_text(resp))


def check_sandbox_guards() -> None:
    """Offline: the keys in .env must pass the sandbox guards while sandbox-only is on."""
    from agentflow.travel.guards import is_sandbox_duffel_token, is_sandbox_liteapi_key

    settings = get_settings()
    if not settings.travel_sandbox_only:
        skip("sandbox guards", "TRAVEL_SANDBOX_ONLY is off")
        return
    problems = []
    if settings.duffel_api_token and not is_sandbox_duffel_token(settings.duffel_api_token):
        problems.append("Duffel token is not a duffel_test_ token")
    if settings.liteapi_api_key and not is_sandbox_liteapi_key(settings.liteapi_api_key):
        problems.append("LiteAPI key is not a sandbox key")
    if problems:
        fail("sandbox guards", "; ".join(problems) + " (booking will be refused)")
    else:
        ok("sandbox guards", "Duffel and LiteAPI keys are sandbox keys")


async def main(include_serpapi: bool) -> int:
    print("Checking each travel provider with one cheap live call...\n")
    db = None
    if include_serpapi:
        from agentflow.db.client import close_client, get_db

        db = get_db()
    providers = default_travel_providers(db)
    try:
        check_sandbox_guards()
        await check_open_meteo(providers)
        await check_geoapify(providers)
        await check_duffel(providers)
        await check_liteapi(providers)
        await check_serpapi(providers, include_serpapi)
    finally:
        await close_travel_providers(providers)
        if include_serpapi:
            await close_client()

    failed = [name for name, status, _ in _results if status == "FAIL"]
    passed = sum(1 for _, status, _ in _results if status == "OK")
    skipped = sum(1 for _, status, _ in _results if status == "SKIP")
    print(f"\n{passed} OK, {len(failed)} FAIL, {skipped} SKIP")
    if failed:
        print("Failed: " + ", ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="One cheap live call per travel provider; prints OK, FAIL or SKIP for each."
    )
    parser.add_argument(
        "--include-serpapi",
        action="store_true",
        help="also run one SerpApi Google Flights search (uses 1 of 250 monthly searches; cached)",
    )
    args = parser.parse_args()
    sys.exit(asyncio.run(main(args.include_serpapi)))
