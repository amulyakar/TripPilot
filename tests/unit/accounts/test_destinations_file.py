"""The curated destinations file: structure and internal consistency (no network).

The values themselves (coordinates, codes, time zones) were verified against Open-Meteo
and Duffel when the file was written; these tests keep the file well-formed and catch a
typo introduced by a later edit (a swapped coordinate, a bad code, a duplicate alias).
"""

import re
from collections import Counter
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest

from agentflow.db.repositories.destinations import DATA_FILE, load_curated

DESTINATIONS = load_curated()
BY_SLUG = {d["slug"]: d for d in DESTINATIONS}

TAG_VOCABULARY = {
    "beach", "food", "heritage", "culture", "museums", "nature", "adventure", "shopping",
    "nightlife", "spiritual", "family", "mountains", "hill-station", "backwaters", "island",
    "desert", "lake", "metropolis",
}

REQUESTED = [
    "delhi", "mumbai", "bengaluru", "goa", "jaipur", "udaipur", "chennai", "kolkata",
    "hyderabad", "kochi", "manali", "shimla", "varanasi", "agra", "pune", "ahmedabad",
    "amritsar", "leh", "srinagar", "rishikesh", "mysuru", "thiruvananthapuram",
    "port-blair", "darjeeling", "ooty", "jodhpur", "jaisalmer", "pondicherry", "hampi",
    "dubai", "singapore", "bangkok", "paris", "london", "bali", "kathmandu", "colombo",
]

# A rough box around each country's territory, to catch a swapped or mistyped coordinate.
COUNTRY_BOX = {
    "IN": (6.0, 37.5, 68.0, 97.5),  # lat min, lat max, lon min, lon max
    "AE": (22.0, 26.5, 51.0, 56.5),
    "SG": (1.1, 1.5, 103.5, 104.1),
    "TH": (5.5, 20.5, 97.0, 106.0),
    "FR": (41.0, 51.5, -5.5, 9.8),
    "GB": (49.5, 61.0, -8.5, 2.0),
    "ID": (-11.0, 6.0, 95.0, 141.0),
    "NP": (26.0, 30.5, 80.0, 88.5),
    "LK": (5.8, 9.9, 79.4, 82.0),
}


def assert_iana_zone(name: str) -> None:
    """A real IANA zone. Windows has no system zone database unless the optional
    `tzdata` package is installed, so without it fall back to the shape check."""
    assert re.fullmatch(r"[A-Z][A-Za-z_]+/[A-Z][A-Za-z_]+(/[A-Z][A-Za-z_]+)?", name), name
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError:
        pass
    except ModuleNotFoundError:
        pass


def test_file_exists_and_has_provenance():
    import json

    payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    assert payload["verified_on"]
    assert "Open-Meteo" in payload["sources"]["location"]
    assert "Duffel" in payload["sources"]["airports"]


def test_about_forty_destinations():
    assert 38 <= len(DESTINATIONS) <= 50


def test_every_requested_city_is_present():
    assert not [slug for slug in REQUESTED if slug not in BY_SLUG]


def test_slugs_are_unique_and_well_formed():
    assert len(BY_SLUG) == len(DESTINATIONS)
    for slug in BY_SLUG:
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug)


@pytest.mark.parametrize("dest", DESTINATIONS, ids=lambda d: d["slug"])
def test_each_destination_is_complete_and_plausible(dest):
    assert dest["name"].strip()
    assert re.fullmatch(r"[A-Z]{2}", dest["country"]["code"])
    assert dest["country"]["name"].strip()
    assert dest["location"]["type"] == "Point"

    lon, lat = dest["location"]["coordinates"]
    assert -90 <= lat <= 90 and -180 <= lon <= 180
    lat_min, lat_max, lon_min, lon_max = COUNTRY_BOX[dest["country"]["code"]]
    assert lat_min <= lat <= lat_max, f"latitude {lat} is outside {dest['country']['code']}"
    assert lon_min <= lon <= lon_max, f"longitude {lon} is outside {dest['country']['code']}"

    assert_iana_zone(dest["timezone"])

    assert dest["tags"], "at least one tag"
    assert set(dest["tags"]) <= TAG_VOCABULARY
    assert len(set(dest["tags"])) == len(dest["tags"])
    assert dest["source"] == "curated"


@pytest.mark.parametrize("dest", DESTINATIONS, ids=lambda d: d["slug"])
def test_airports_are_well_formed(dest):
    codes = [a["iata"] for a in dest["airports"]]
    assert len(set(codes)) == len(codes)
    for airport in dest["airports"]:
        assert re.fullmatch(r"[A-Z]{3}", airport["iata"])
        assert airport["name"].strip()
        assert 0 <= airport["distance_km"] <= 160


def test_indian_cities_use_the_indian_timezone_and_country():
    for dest in DESTINATIONS:
        if dest["country"]["code"] == "IN":
            assert dest["timezone"] == "Asia/Kolkata", dest["slug"]
    assert BY_SLUG["dubai"]["timezone"] == "Asia/Dubai"
    assert BY_SLUG["london"]["timezone"] == "Europe/London"
    assert BY_SLUG["paris"]["timezone"] == "Europe/Paris"


def test_known_primary_airports():
    expected = {
        "delhi": "DEL", "mumbai": "BOM", "bengaluru": "BLR", "goa": "GOI", "jaipur": "JAI",
        "chennai": "MAA", "kolkata": "CCU", "hyderabad": "HYD", "kochi": "COK",
        "dubai": "DXB", "singapore": "SIN", "bangkok": "BKK", "paris": "CDG",
        "london": "LHR", "kathmandu": "KTM", "colombo": "CMB", "bali": "DPS",
    }
    for slug, code in expected.items():
        assert BY_SLUG[slug]["airports"][0]["iata"] == code, slug


def test_popular_ranks_are_unique_positive_integers():
    ranks = [d["popular_rank"] for d in DESTINATIONS if "popular_rank" in d]
    assert ranks and len(ranks) == len(set(ranks))
    assert all(isinstance(r, int) and r >= 1 for r in ranks)
    assert BY_SLUG["goa"]["popular_rank"] == 1


def test_no_alias_is_claimed_by_two_destinations():
    # An alias that resolves to two places would make `resolve_destination` ambiguous.
    seen: Counter[str] = Counter()
    for dest in DESTINATIONS:
        for name in {dest["name"], *dest["aliases"]}:
            seen[name.casefold()] += 1
    assert [name for name, count in seen.items() if count > 1] == []


def test_the_aliases_people_actually_type_are_present():
    assert "Bangalore" in BY_SLUG["bengaluru"]["aliases"]
    assert "Bombay" in BY_SLUG["mumbai"]["aliases"]
    assert "Panjim" in BY_SLUG["goa"]["aliases"]
    assert "Calcutta" in BY_SLUG["kolkata"]["aliases"]
    assert "Madras" in BY_SLUG["chennai"]["aliases"]
    assert "Trivandrum" in BY_SLUG["thiruvananthapuram"]["aliases"]
    assert "Puducherry" in BY_SLUG["pondicherry"]["aliases"]
