"""scripts/seed_destinations.py: seeding, and the offline-testable live-verification logic."""

from __future__ import annotations

import copy

import httpx
import pytest

from agentflow.db.repositories.destinations import load_curated
from scripts import seed_destinations as script

CURATED = load_curated()


# --- seeding -------------------------------------------------------------------------------


async def test_run_seed_seeds_a_named_prefix_and_is_idempotent(scratch_name, scratch_trio, capsys):
    assert await script.run_seed(scratch_name) == 0
    out = capsys.readouterr().out
    assert f"'{scratch_name}'" in out and f"{len(CURATED)} inserted" in out
    db = scratch_trio
    assert await db.destinations.count_documents({}) == len(CURATED)
    assert db.databases["travel"].name == f"{scratch_name}_travel"
    assert "destinations_geo" in await db.destinations.index_information()

    assert await script.run_seed(scratch_name) == 0
    assert "0 inserted" in capsys.readouterr().out
    assert await db.destinations.count_documents({}) == len(CURATED)


async def test_seed_destinations_function(adb):
    assert await script.seed_destinations(adb) == {
        "total": len(CURATED), "inserted": len(CURATED), "updated": 0,
    }


# --- verification, against a stand-in for the two APIs ---------------------------------------


def fake_world(destinations: list[dict], *, drift: dict[str, float] | None = None,
               drop_airports: set[str] | None = None, rename_airports: set[str] | None = None,
               wrong_zone: set[str] | None = None) -> httpx.AsyncClient:
    """An HTTP client answering like Open-Meteo and Duffel would if the file were right,
    with optional corruption to prove the verifier notices it."""
    drift = drift or {}
    drop_airports = drop_airports or set()
    rename_airports = rename_airports or set()
    wrong_zone = wrong_zone or set()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "geocoding-api.open-meteo.com":
            term = request.url.params["name"].casefold()
            country = request.url.params["countryCode"]
            results = []
            for dest in destinations:
                names = {dest["name"].casefold(), *(a.casefold() for a in dest["aliases"])}
                if term in names and dest["country"]["code"] == country:
                    lon, lat = dest["location"]["coordinates"]
                    results.append({
                        "name": dest["name"], "latitude": lat + drift.get(dest["slug"], 0.0), "longitude": lon,
                        "country_code": country,
                        "timezone": "Mars/Olympus" if dest["slug"] in wrong_zone else dest["timezone"],
                    })
            return httpx.Response(200, json={"results": results})
        assert request.url.host == "api.duffel.com"
        assert request.headers["authorization"] == "Bearer duffel_test_not_real"
        code = request.url.params["query"]
        data = []
        for dest in destinations:
            for airport in dest["airports"]:
                if airport["iata"] == code and dest["slug"] not in drop_airports:
                    name = "Totally Different Airport" if dest["slug"] in rename_airports else airport["name"]
                    data.append({"type": "airport", "iata_code": code, "name": name,
                                 "iata_country_code": dest["country"]["code"]})
        return httpx.Response(200, json={"data": data})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def verify(destinations, http):
    async with http:
        return await script.verify_all(
            destinations, http, duffel_token="duffel_test_not_real", pause=0
        )


async def test_a_correct_file_verifies_cleanly():
    assert await verify(CURATED, fake_world(CURATED)) == {}


async def test_a_moved_coordinate_is_caught():
    moved = copy.deepcopy(CURATED)
    next(d for d in moved if d["slug"] == "jaipur")["location"]["coordinates"][1] += 1.0  # ~110 km
    failures = await verify(moved, fake_world(CURATED))
    assert list(failures) == ["jaipur"]
    assert "km from the stored point" in failures["jaipur"][0]


async def test_a_small_drift_is_tolerated():
    assert await verify(CURATED, fake_world(CURATED, drift={"goa": 0.01})) == {}  # ~1 km


async def test_a_wrong_timezone_is_caught():
    failures = await verify(CURATED, fake_world(CURATED, wrong_zone={"delhi"}))
    assert list(failures) == ["delhi"]
    assert "time zone" in failures["delhi"][0]


async def test_an_airport_that_duffel_does_not_list_is_caught():
    failures = await verify(CURATED, fake_world(CURATED, drop_airports={"hampi"}))
    assert list(failures) == ["hampi"]
    assert "VDY" in failures["hampi"][0]


async def test_an_airport_with_a_different_name_is_caught():
    failures = await verify(CURATED, fake_world(CURATED, rename_airports={"london"}))
    assert list(failures) == ["london"]
    assert "Totally Different Airport" in failures["london"][0]


async def test_a_place_the_geocoder_does_not_know_is_caught():
    bogus = copy.deepcopy(CURATED[:2])
    bogus[0].update(name="Nowhereville", aliases=[])
    failures = await verify(bogus, fake_world(CURATED))
    assert list(failures) == [bogus[0]["slug"]]
    assert "found nothing" in failures[bogus[0]["slug"]][0]


async def test_aliases_are_used_when_the_name_alone_finds_the_wrong_place():
    # Goa: the name "Goa" is not a geocoder entry (it returns villages); the alias Panjim is.
    goa = [d for d in CURATED if d["slug"] == "goa"]
    stand_in = copy.deepcopy(goa)
    stand_in[0]["name"] = "Goa (state)"
    assert await verify(goa, fake_world(stand_in + [{**goa[0], "name": "Panjim", "aliases": []}])) == {}


def test_haversine_known_distances():
    # Delhi to Mumbai is about 1150 km.
    assert 1100 < script.haversine_km(28.6519, 77.2315, 19.0728, 72.8826) < 1200
    assert script.haversine_km(10, 10, 10, 10) == 0
