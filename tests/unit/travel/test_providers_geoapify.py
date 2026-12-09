"""Geoapify places: interest mapping, normalisation, de-duplication, rate spacing."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

import httpx
import pytest

from agentflow.travel.models import Place
from agentflow.travel.providers.geoapify import (
    DEFAULT_SIGHT_CATEGORIES,
    FOOD_CATEGORIES,
    INTEREST_CATEGORIES,
    MAX_SIGHT_GROUPS,
    GeoapifyPlaces,
    category_label,
    feature_to_place,
    food_categories,
    haversine_m,
    merge_places,
    osm_map_url,
    sight_category_groups,
)

FIXTURES = Path(__file__).parent.parent.parent / "fixtures" / "travel" / "providers"
KEY = "geo-test-key-123"
LAT, LON = 15.4957, 73.8262

# Category names confirmed against the live API (the API answers 400 for an unknown one,
# so a typo in the mapping would silently break an interest).
LIVE_VERIFIED = {
    "beach", "heritage", "tourism.sights.fort", "tourism.sights.castle",
    "tourism.sights.ruines", "tourism.sights.archaeological_site", "tourism.sights.memorial",
    "entertainment.museum", "entertainment.culture", "tourism.attraction.artwork",
    "tourism.attraction.viewpoint", "leisure.park", "natural.water", "natural.forest",
    "natural.mountain", "national_park", "commercial.shopping_mall", "commercial.marketplace",
    "commercial.gift_and_souvenir", "catering.bar", "catering.pub", "adult.nightclub",
    "religion.place_of_worship", "activity", "sport", "entertainment.water_park",
    "entertainment.theme_park", "tourism.sights", "tourism.attraction", "catering.restaurant",
    "catering.cafe", "catering.fast_food",
}


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def client_for(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def make(handler, **kw) -> GeoapifyPlaces:
    kw.setdefault("min_interval", 0)
    kw.setdefault("backoff", 0)
    return GeoapifyPlaces(api_key=KEY, client=client_for(handler), **kw)


def routed(request: httpx.Request) -> httpx.Response:
    """Food categories -> the food fixture; everything else -> the sights fixture."""
    cats = request.url.params["categories"]
    if cats.startswith("catering"):
        return httpx.Response(200, json=load("geoapify_food_panaji.json"))
    if cats == "beach":
        return httpx.Response(200, json=load("geoapify_beach_panaji.json"))
    return httpx.Response(200, json=load("geoapify_sights_panaji.json"))


# --- the interest mapping ----------------------------------------------------------------


def test_every_mapped_category_is_a_live_verified_one():
    used = set()
    for categories in INTEREST_CATEGORIES.values():
        used.update(categories.split(","))
    used.update(FOOD_CATEGORIES.split(","))
    used.update(DEFAULT_SIGHT_CATEGORIES.split(","))
    assert used <= LIVE_VERIFIED, sorted(used - LIVE_VERIFIED)
    assert all(re.fullmatch(r"[a-z_]+(\.[a-z_]+)*", c) for c in used)


@pytest.mark.parametrize(
    "interests,expected",
    [
        (["beaches"], "beach"),
        (["Beach life"], "beach"),
        (["museums"], "entertainment.museum"),
        (["history"], "heritage"),
        (["nature"], "leisure.park"),
        (["shopping"], "commercial.shopping_mall"),
        (["nightlife"], "catering.bar"),
        (["temples"], "religion.place_of_worship"),
        (["adventure"], "activity"),
        (["viewpoints"], "tourism.attraction.viewpoint"),
    ],
)
def test_each_interest_maps_to_its_categories(interests, expected):
    groups = sight_category_groups(interests)
    assert any(expected in g.split(",") for g in groups), groups


@pytest.mark.parametrize("interests", [[], [""], ["quantum physics"], ["food"], ["seafood", "street food"]])
def test_no_sight_interest_falls_back_to_the_default_categories(interests):
    assert sight_category_groups(interests) == [DEFAULT_SIGHT_CATEGORIES]


def test_multiple_interests_make_one_group_each_without_duplicates():
    groups = sight_category_groups(["beaches", "history", "museums", "beaches"])
    assert len(groups) == 3 and len(set(groups)) == 3


def test_a_long_interest_list_is_capped_so_it_cannot_fan_out_into_a_burst():
    groups = sight_category_groups(
        ["beaches", "history", "museums", "nature", "shopping", "nightlife", "temples", "adventure"]
    )
    assert len(groups) == MAX_SIGHT_GROUPS


@pytest.mark.parametrize("interest", ["seafood", "comfort", "party", "passport control", "interview"])
def test_interests_match_whole_words_not_substrings(interest):
    """"seafood" is not "sea", "comfort" is not "fort", "party" is not "art"."""
    assert sight_category_groups([interest]) == [DEFAULT_SIGHT_CATEGORIES]


@pytest.mark.parametrize(
    "interest,expected",
    [("art", "entertainment.culture"), ("bars", "catering.bar"), ("forts", "tourism.sights.fort"),
     ("hiking", "natural.mountain"), ("historic sites", "heritage"), ("theme parks", "entertainment.theme_park")],
)
def test_short_words_and_stems_still_match(interest, expected):
    assert any(expected in g.split(",") for g in sight_category_groups([interest]))


def test_food_interests_steer_the_food_search_only():
    assert food_categories(["beaches"]) == FOOD_CATEGORIES
    assert "catering.fast_food" in food_categories(["street food"]).split(",")


# --- normalisation -----------------------------------------------------------------------


def test_feature_to_place_builds_the_contract_shape_from_a_real_feature():
    feature = load("geoapify_food_panaji.json")["features"][3]  # Kokni Kanteen, seafood
    place = feature_to_place(feature, "food", (LAT, LON))

    assert isinstance(place, Place)
    assert (place.name, place.kind, place.category) == ("Kokni Kanteen", "food", "restaurant")
    assert place.cuisine == "seafood"
    assert place.distance_m == 144
    assert place.lat and place.lon
    assert place.map_url == "https://www.openstreetmap.org/node/" + str(
        feature["properties"]["datasource"]["raw"]["osm_id"]
    )
    assert not place.address.startswith("Kokni Kanteen")  # the repeated name is trimmed
    assert place.place_id


def test_unnamed_places_are_dropped():
    features = load("geoapify_sights_panaji.json")["features"]
    unnamed = [f for f in features if not f["properties"].get("name")]
    assert unnamed, "the recorded response should contain unnamed features"
    assert all(feature_to_place(f, "sight", (LAT, LON)) is None for f in unnamed)


def test_a_missing_distance_is_computed_from_coordinates():
    feature = json.loads(json.dumps(load("geoapify_beach_panaji.json")["features"][0]))
    del feature["properties"]["distance"]
    place = feature_to_place(feature, "sight", (LAT, LON))
    assert place.distance_m is not None and abs(place.distance_m - 1990) < 400


def test_osm_map_url_falls_back_to_a_coordinate_link():
    assert osm_map_url(15.1, 73.9, "w", 123) == "https://www.openstreetmap.org/way/123"
    assert osm_map_url(15.1, 73.9) == "https://www.openstreetmap.org/?mlat=15.1&mlon=73.9#map=17/15.1/73.9"


def test_haversine_is_roughly_right():
    assert haversine_m(0, 0, 0, 0) == 0
    assert 110_000 < haversine_m(0, 0, 1, 0) < 112_000  # one degree of latitude


@pytest.mark.parametrize(
    "categories,label",
    [
        (["catering", "catering.restaurant", "catering.restaurant.pizza"], "restaurant"),
        (["catering", "catering.cafe"], "cafe"),
        (["beach"], "beach"),
        (["entertainment", "entertainment.museum"], "museum"),
        (["tourism", "tourism.attraction", "tourism.attraction.viewpoint"], "viewpoint"),
        (["religion", "religion.place_of_worship", "religion.place_of_worship.hinduism"], "temple"),
        (["religion", "religion.place_of_worship", "religion.place_of_worship.christianity"], "church"),
        (["something.unmapped.thing"], "thing"),
        ([], "place"),
    ],
)
def test_category_label(categories, label):
    assert category_label(categories) == label


def test_merge_dedupes_by_id_and_by_name_and_sorts_by_distance():
    def p(pid, name, dist, category="beach"):
        return Place(pid, name, "sight", category, distance_m=dist)

    merged = merge_places(
        [
            [p("1", "Calangute Beach", 900), p("2", "Baga Beach", 400)],
            [p("1", "Calangute Beach", 900), p("3", "calangute  beach!", 950), p("4", "Fort", 200, "fort")],
        ],
        limit=10,
    )
    assert [x.name for x in merged] == ["Fort", "Baga Beach", "Calangute Beach"]


def test_merge_interleaves_batches_so_a_dense_category_cannot_crowd_out_the_rest():
    dense = [Place(f"b{i}", f"Bar {i}", "sight", "bar", distance_m=10 + i) for i in range(10)]
    rare = [Place("f1", "Old Fort", "sight", "fort", distance_m=5000)]
    merged = merge_places([dense, rare], limit=3)
    assert "Old Fort" in [x.name for x in merged]
    assert [x.distance_m for x in merged] == sorted(x.distance_m for x in merged)


# --- nearby() ----------------------------------------------------------------------------


async def test_nearby_returns_flat_food_and_sight_places_nearest_first():
    resp = await make(routed).nearby(LAT, LON, [], limit_food=4, limit_sights=5)

    assert resp.ok
    assert isinstance(resp.data, list) and all(isinstance(p, Place) for p in resp.data)
    food = [p for p in resp.data if p.kind == "food"]
    sights = [p for p in resp.data if p.kind == "sight"]
    assert len(food) == 4 and len(sights) == 5
    assert [p.distance_m for p in food] == sorted(p.distance_m for p in food)
    assert [p.distance_m for p in sights] == sorted(p.distance_m for p in sights)
    assert all(p.name for p in resp.data)  # unnamed places never get through
    assert all(p.map_url.startswith("https://www.openstreetmap.org/") for p in resp.data)
    # "Kokni Kanteen" is listed twice by Geoapify (restaurant and seafood restaurant).
    assert [p.name for p in food].count("Kokni Kanteen") == 1


async def test_nearby_sends_the_documented_query():
    seen = []

    def handler(request):
        seen.append(request)
        return routed(request)

    await make(handler).nearby(LAT, LON, ["beaches"], radius_m=9000)

    assert seen and all(str(r.url).startswith("https://api.geoapify.com/v2/places?") for r in seen)
    params = [dict(r.url.params) for r in seen]
    assert all(p["apiKey"] == KEY for p in params)
    assert all(p["filter"] == f"circle:{LON},{LAT},9000" for p in params)
    assert all(p["bias"] == f"proximity:{LON},{LAT}" for p in params)
    categories = [p["categories"] for p in params]
    assert FOOD_CATEGORIES in categories
    assert "beach" in categories
    assert DEFAULT_SIGHT_CATEGORIES not in categories or len(categories) > 2  # only as a top-up


async def test_nearby_default_interests_search_the_default_sight_categories():
    seen = []

    def handler(request):
        seen.append(request.url.params["categories"])
        return routed(request)

    await make(handler).nearby(LAT, LON, [])
    assert seen == [FOOD_CATEGORIES, DEFAULT_SIGHT_CATEGORIES]


async def test_each_interest_group_is_its_own_request_and_results_are_merged():
    seen = []

    def handler(request):
        seen.append(request.url.params["categories"])
        return routed(request)

    resp = await make(handler).nearby(LAT, LON, ["beaches", "history"], limit_sights=8)

    assert resp.ok
    assert sum(1 for c in seen if c == "beach") == 1
    assert any(c.startswith("heritage") for c in seen)
    assert any(p.category == "beach" for p in resp.data)


async def test_one_failed_search_leaves_the_other_results():
    def handler(request):
        if request.url.params["categories"].startswith("catering"):
            return httpx.Response(500, json={"message": "oops"})
        return routed(request)

    resp = await make(handler).nearby(LAT, LON, [])
    assert resp.ok
    assert resp.data and all(p.kind == "sight" for p in resp.data)
    assert any("Restaurant search failed" in w for w in resp.warnings)


async def test_everything_failing_is_ok_false_and_never_leaks_the_key():
    def handler(request):
        return httpx.Response(401, json={"statusCode": 401, "error": "Unauthorized", "message": f"Invalid apiKey {KEY}"})

    resp = await make(handler).nearby(LAT, LON, [])
    assert not resp.ok and resp.warnings
    assert KEY not in json.dumps(resp.warnings)


async def test_a_bad_category_response_is_reported_not_raised():
    def handler(request):
        return httpx.Response(
            400, json={"statusCode": 400, "error": "Bad Request", "message": 'Category "foo.bar" is not supported.'}
        )

    resp = await make(handler).nearby(LAT, LON, [])
    assert not resp.ok and "not supported" in " ".join(resp.warnings)


async def test_timeouts_come_back_as_warnings():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    resp = await make(handler).nearby(LAT, LON, [])
    assert not resp.ok and "timed out" in " ".join(resp.warnings)


async def test_a_response_with_nothing_named_is_reported():
    def handler(request):
        return httpx.Response(200, json={"type": "FeatureCollection", "features": []})

    resp = await make(handler).nearby(LAT, LON, [])
    assert not resp.ok and "No named" in resp.warnings[-1]


async def test_an_unexpected_shape_is_contained():
    def handler(request):
        return httpx.Response(200, json={"unexpected": True})

    resp = await make(handler).nearby(LAT, LON, [])
    assert not resp.ok and "unexpected response shape" in " ".join(resp.warnings)


async def test_missing_key_means_unavailable_and_no_request():
    def handler(request):  # pragma: no cover - must not be called
        raise AssertionError("no request expected")

    provider = GeoapifyPlaces(api_key="", client=client_for(handler))
    assert provider.available() is False
    resp = await provider.nearby(LAT, LON, [])
    assert not resp.ok and "GEOAPIFY_API_KEY" in resp.warnings[0]


async def test_requests_are_spaced_to_respect_the_rate_limit():
    stamps = []

    def handler(request):
        stamps.append(time.monotonic())
        return routed(request)

    await make(handler, min_interval=0.08).nearby(LAT, LON, ["beaches", "history", "museums"])

    assert len(stamps) >= 4
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    assert min(gaps) >= 0.06, gaps  # 0.08 s target, minus scheduler jitter
