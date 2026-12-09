"""Destinations: the seed, search, name resolution, nearby lookup and the HTTP route."""

import pytest

from agentflow.db.repositories.destinations import (
    load_curated,
    nearby,
    public_destination,
    resolve_destination,
    search_destinations,
    seed_curated,
)
from tests.integration.accounts.conftest import bearer

CURATED = load_curated()


@pytest.fixture
async def seeded(adb):
    await seed_curated(adb)
    return adb


def slugs(docs):
    return [d["slug"] for d in docs]


# --- seed -------------------------------------------------------------------------------


async def test_seed_inserts_every_curated_destination_and_passes_the_validator(adb):
    result = await seed_curated(adb)
    assert result == {"total": len(CURATED), "inserted": len(CURATED), "updated": 0}
    assert await adb.destinations.count_documents({}) == len(CURATED)


async def test_seed_is_idempotent_and_keeps_created_at(adb):
    await seed_curated(adb)
    first = {d["slug"]: d for d in await adb.destinations.find({}).to_list(100)}
    again = await seed_curated(adb)
    assert again == {"total": len(CURATED), "inserted": 0, "updated": len(CURATED)}
    second = {d["slug"]: d for d in await adb.destinations.find({}).to_list(100)}
    assert len(second) == len(first)
    for slug, doc in second.items():
        assert doc["created_at"] == first[slug]["created_at"]
        assert doc["_id"] == first[slug]["_id"]
        assert doc["updated_at"] >= first[slug]["updated_at"]


async def test_seed_refreshes_curated_fields_but_leaves_other_destinations_alone(adb):
    await seed_curated(adb)
    await adb.destinations.update_one({"slug": "goa"}, {"$set": {"tags": ["stale"]}})
    extra = {"slug": "extra", "name": "Extra", "country": {"name": "India", "code": "IN"},
             "location": {"type": "Point", "coordinates": [77.0, 20.0]},
             "created_at": (await adb.destinations.find_one({}))["created_at"]}
    await adb.destinations.insert_one(extra)
    await seed_curated(adb)
    assert "stale" not in (await adb.destinations.find_one({"slug": "goa"}))["tags"]
    assert await adb.destinations.count_documents({"slug": "extra"}) == 1


async def test_seeded_documents_have_the_documented_shape(seeded):
    goa = await seeded.destinations.find_one({"slug": "goa"})
    assert goa["schema_version"] == 2
    assert goa["location"] == {"type": "Point", "coordinates": [73.8262, 15.4957]}
    assert goa["country"] == {"name": "India", "code": "IN"}
    assert goa["timezone"] == "Asia/Kolkata"
    assert goa["airports"][0]["iata"] == "GOI"
    assert goa["popular_rank"] == 1
    assert goa["source"] == "curated"
    assert goa["created_at"] and goa["updated_at"]


# --- search -------------------------------------------------------------------------------


async def test_empty_query_returns_the_popular_destinations_in_rank_order(seeded):
    docs = await search_destinations(seeded, "", 8)
    assert len(docs) == 8
    assert docs[0]["slug"] == "goa"
    ranks = [d["popular_rank"] for d in docs]
    assert ranks == sorted(ranks)


async def test_empty_and_blank_and_none_queries_are_the_same(seeded):
    a = slugs(await search_destinations(seeded, "", 5))
    assert slugs(await search_destinations(seeded, "   ", 5)) == a
    assert slugs(await search_destinations(seeded, None, 5)) == a


async def test_popular_list_contains_only_ranked_destinations(seeded):
    docs = await search_destinations(seeded, "", 50)
    assert docs and all("popular_rank" in d for d in docs)
    assert len(docs) == sum("popular_rank" in d for d in CURATED)


async def test_the_limit_is_respected_and_clamped(seeded):
    assert len(await search_destinations(seeded, "", 3)) == 3
    assert len(await search_destinations(seeded, "a", 4)) == 4
    assert len(await search_destinations(seeded, "", 0)) == 1  # clamped up
    assert len(await search_destinations(seeded, "", 10_000)) <= 50


@pytest.mark.parametrize("typed", ["goa", "GOA", "Goa", "gOa"])
async def test_search_is_case_insensitive(seeded, typed):
    assert slugs(await search_destinations(seeded, typed, 5))[0] == "goa"


async def test_prefix_matches_names_and_aliases(seeded):
    # "ban" starts the name Bangkok and the aliases Bangalore (Bengaluru) and Banaras (Varanasi).
    assert {"bangkok", "bengaluru", "varanasi"} <= set(slugs(await search_destinations(seeded, "ban", 10)))


async def test_alias_match_finds_the_destination(seeded):
    assert slugs(await search_destinations(seeded, "Bombay", 5))[0] == "mumbai"
    assert slugs(await search_destinations(seeded, "panjim", 5))[0] == "goa"
    assert slugs(await search_destinations(seeded, "Calcutta", 5))[0] == "kolkata"
    assert slugs(await search_destinations(seeded, "Trivandrum", 5))[0] == "thiruvananthapuram"


async def test_alias_prefix_match(seeded):
    assert "bengaluru" in slugs(await search_destinations(seeded, "Bangal", 5))
    assert "mumbai" in slugs(await search_destinations(seeded, "Bomb", 5))


async def test_airport_code_finds_the_city(seeded):
    assert slugs(await search_destinations(seeded, "DEL", 5))[0] == "delhi"
    assert slugs(await search_destinations(seeded, "goi", 5))[0] == "goa"
    assert slugs(await search_destinations(seeded, "LHR", 5))[0] == "london"


async def test_exact_matches_rank_before_prefix_and_substring_matches(seeded):
    result = slugs(await search_destinations(seeded, "Goa", 10))
    assert result[0] == "goa"


async def test_a_prefix_ranks_before_a_substring(seeded):
    # "pur" is the end of Jaipur/Udaipur/Raipur-like names but the start of nothing: both are
    # substring matches; "pun" starts Pune.
    result = slugs(await search_destinations(seeded, "pun", 10))
    assert result[0] == "pune"


async def test_within_a_relevance_class_the_popular_city_comes_first(seeded):
    # Chennai (rank 8) and Chandigarh (unranked) both start with "ch"; the ranked one leads.
    result = slugs(await search_destinations(seeded, "ch", 50))
    assert result.index("chennai") < result.index("chandigarh")


async def test_search_with_no_match_is_empty(seeded):
    assert await search_destinations(seeded, "zzzzqqqq", 5) == []


async def test_regex_characters_in_the_query_are_taken_literally(seeded):
    for hostile in [".*", "(", "[a-", "\\", "^$", "a|b", "+++", "{1,"]:
        assert await search_destinations(seeded, hostile, 5) == []


async def test_search_matches_the_slug_too(seeded):
    assert slugs(await search_destinations(seeded, "port-blair", 3))[0] == "port-blair"
    assert slugs(await search_destinations(seeded, "port blair", 3))[0] == "port-blair"


async def test_international_cities_are_searchable(seeded):
    for typed, slug in (("dubai", "dubai"), ("paris", "paris"), ("london", "london"),
                        ("singapore", "singapore"), ("bangkok", "bangkok"), ("bali", "bali"),
                        ("kathmandu", "kathmandu"), ("colombo", "colombo")):
        assert slugs(await search_destinations(seeded, typed, 3))[0] == slug


# --- resolve --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("goa", "goa"), ("Goa", "goa"), ("GOA", "goa"),
        ("Panaji", "goa"), ("panjim", "goa"), ("North Goa", "goa"),
        ("Bangalore", "bengaluru"), ("bengaluru", "bengaluru"), ("BENGALURU", "bengaluru"),
        ("Bombay", "mumbai"), ("Mumbai", "mumbai"),
        ("Port Blair", "port-blair"), ("port-blair", "port-blair"),
        ("  Delhi  ", "delhi"), ("New Delhi", "delhi"),
        ("Puducherry", "pondicherry"), ("Pondicherry", "pondicherry"),
        ("Ooty", "ooty"), ("Udhagamandalam", "ooty"),
    ],
)
async def test_resolve_exact_slug_name_or_alias(seeded, name, slug):
    doc = await resolve_destination(seeded, name)
    assert doc is not None and doc["slug"] == slug


async def test_resolve_strips_a_trailing_country_or_state(seeded):
    assert (await resolve_destination(seeded, "Goa, India"))["slug"] == "goa"
    assert (await resolve_destination(seeded, "Bangalore, Karnataka, India"))["slug"] == "bengaluru"


@pytest.mark.parametrize("name", ["Gooa", "Del", "Banga", "nowhere", "", "   ", None])
async def test_resolve_is_exact_only_and_returns_none_otherwise(seeded, name):
    assert await resolve_destination(seeded, name) is None


async def test_resolve_does_not_treat_input_as_a_pattern(seeded):
    assert await resolve_destination(seeded, ".*") is None
    assert await resolve_destination(seeded, "G.a") is None


async def test_resolve_returns_the_full_document(seeded):
    doc = await resolve_destination(seeded, "Bombay")
    assert doc["location"]["type"] == "Point"
    assert doc["airports"][0]["iata"] == "BOM"
    assert doc["timezone"] == "Asia/Kolkata"


# --- nearby ---------------------------------------------------------------------------------


async def test_nearby_returns_destinations_in_range_nearest_first(seeded):
    # Close to Goa (Panaji) at 15.4957, 73.8262
    result = await nearby(seeded, lon=73.83, lat=15.49, max_km=1000)
    assert result[0]["slug"] == "goa"
    distances = [d["distance_km"] for d in result]
    assert distances == sorted(distances)
    assert distances[0] < 2
    assert "mumbai" in slugs(result)  # about 430 km away


async def test_nearby_respects_max_km(seeded):
    near = await nearby(seeded, lon=73.83, lat=15.49, max_km=50)
    assert slugs(near) == ["goa"]
    assert await nearby(seeded, lon=0.0, lat=0.0, max_km=100) == []


async def test_nearby_limit(seeded):
    assert len(await nearby(seeded, lon=77.2, lat=28.6, max_km=5000, limit=3)) == 3


async def test_nearby_uses_the_geo_index(seeded):
    plan = await seeded.destinations.find(
        {"location": {"$near": {"$geometry": {"type": "Point", "coordinates": [77.2, 28.6]}, "$maxDistance": 1000}}}
    ).explain()
    assert "destinations_geo" in str(plan["queryPlanner"]["winningPlan"])


async def test_nearby_distance_is_plausible(seeded):
    # Delhi to Agra is about 180 km by air.
    delhi = await resolve_destination(seeded, "delhi")
    lon, lat = delhi["location"]["coordinates"]
    result = await nearby(seeded, lon=lon, lat=lat, max_km=300)
    agra = next(d for d in result if d["slug"] == "agra")
    assert 160 <= agra["distance_km"] <= 200


# --- the API view ---------------------------------------------------------------------------


async def test_public_destination_shape(seeded):
    doc = await seeded.destinations.find_one({"slug": "goa"})
    assert public_destination(doc) == {
        "slug": "goa", "name": "Goa", "country": "India", "country_code": "IN",
        "iata_codes": ["GOI", "GOX"], "lat": 15.4957, "lon": 73.8262,
        "timezone": "Asia/Kolkata", "tags": ["beach", "nightlife", "food", "heritage"],
        "popular": True,
    }


async def test_public_destination_of_an_unranked_city_is_not_popular(seeded):
    doc = await seeded.destinations.find_one({"slug": "munnar"})
    assert public_destination(doc)["popular"] is False


async def test_public_destination_for_a_city_without_airports(seeded):
    await seeded.destinations.update_one({"slug": "munnar"}, {"$set": {"airports": []}})
    assert public_destination(await seeded.destinations.find_one({"slug": "munnar"}))["iata_codes"] == []


# --- HTTP -----------------------------------------------------------------------------------


async def test_route_requires_auth(http, seeded):
    assert (await http.get("/api/destinations")).status_code == 401


async def test_route_returns_popular_cities_for_an_empty_query(http, user_token, seeded):
    response = await http.get("/api/destinations", headers=bearer(user_token))
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 8
    assert items[0]["slug"] == "goa"
    assert all(item["popular"] for item in items)
    assert set(items[0]) == {
        "slug", "name", "country", "country_code", "iata_codes", "lat", "lon",
        "timezone", "tags", "popular",
    }


async def test_route_searches_with_q_and_limit(http, user_token, seeded):
    response = await http.get("/api/destinations", params={"q": "bom", "limit": 3}, headers=bearer(user_token))
    items = response.json()["items"]
    assert items[0]["slug"] == "mumbai"
    assert items[0]["iata_codes"] == ["BOM"]
    assert len(items) <= 3


async def test_route_finds_cities_by_alias(http, user_token, seeded):
    items = (await http.get("/api/destinations", params={"q": "bangalore"}, headers=bearer(user_token))).json()["items"]
    assert items[0]["slug"] == "bengaluru"


async def test_route_with_no_match_is_an_empty_list(http, user_token, seeded):
    response = await http.get("/api/destinations", params={"q": "zzzz"}, headers=bearer(user_token))
    assert response.status_code == 200 and response.json() == {"items": []}


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 51}, {"limit": "x"}, {"q": "x" * 81}])
async def test_route_validates_its_parameters(http, user_token, seeded, params):
    assert (await http.get("/api/destinations", params=params, headers=bearer(user_token))).status_code == 422


async def test_route_works_on_an_unseeded_database(http, user_token):
    assert (await http.get("/api/destinations", headers=bearer(user_token))).json() == {"items": []}

