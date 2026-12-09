"""Geoapify Places: restaurants, cafes and sights around a point.

    GET https://api.geoapify.com/v2/places?categories=...&filter=circle:lon,lat,r
        &bias=proximity:lon,lat&limit=N&apiKey=...

Free plan: 3,000 credits a day and a limit of about 5 requests a second, which
this client respects with a small spacing gate. Places by Geoapify; the data is
(c) OpenStreetMap contributors (ODbL). Both credits are shown in docs/PROVIDERS.md.

Interests are free text from the trip form ("beaches", "street food",
"temples"), so they are mapped onto Geoapify's category tree by keyword. Every
category string in `INTEREST_CATEGORIES` was checked against the live API —
Geoapify answers 400 for a category it does not know, and one wrong name would
sink the whole call.
"""

from __future__ import annotations

import math
import re
from typing import Any

import httpx

from agentflow.config import get_settings
from agentflow.logging import get_logger
from agentflow.travel.models import Place, ProviderResponse
from agentflow.travel.providers._http import (
    DEFAULT_BACKOFF_S,
    DEFAULT_TIMEOUT_S,
    OwnedClient,
    Spacer,
    error_message,
    redact,
    send,
)

PLACES_URL = "https://api.geoapify.com/v2/places"
ATTRIBUTION = "Places by Geoapify / OpenStreetMap contributors"

#: Free-plan ceiling is 5 requests/second; stay just under it.
MIN_INTERVAL_S = 0.22

FOOD_CATEGORIES = "catering.restaurant,catering.cafe"
DEFAULT_SIGHT_CATEGORIES = "tourism.sights,tourism.attraction"
MAX_SIGHT_GROUPS = 4

log = get_logger("agentflow.travel.geoapify")

# keyword (matched as a substring of the lower-cased interest) -> categories.
# Order matters only for readability; every matching group is used.
INTEREST_CATEGORIES: dict[str, str] = {
    "beach": "beach",
    "sea": "beach",
    "seaside": "beach",
    "coast": "beach",
    "island": "beach",
    "histor": "heritage,tourism.sights.fort,tourism.sights.castle,tourism.sights.ruines,"
    "tourism.sights.archaeological_site",
    "heritage": "heritage,tourism.sights.fort,tourism.sights.castle,tourism.sights.ruines,"
    "tourism.sights.archaeological_site",
    "fort": "tourism.sights.fort,tourism.sights.castle",
    "monument": "tourism.sights.memorial,heritage",
    "museum": "entertainment.museum,entertainment.culture",
    "art": "entertainment.culture,tourism.attraction.artwork",
    "cultur": "entertainment.culture,entertainment.museum",
    "nature": "leisure.park,natural.water,natural.forest,natural.mountain,national_park",
    "park": "leisure.park,national_park",
    "hike": "natural.mountain,natural.forest,national_park",
    "hiking": "natural.mountain,natural.forest,national_park",
    "trek": "natural.mountain,natural.forest,national_park",
    "wildlife": "national_park,natural.forest",
    "lake": "natural.water",
    "view": "tourism.attraction.viewpoint",
    "scenic": "tourism.attraction.viewpoint,natural.mountain",
    "shop": "commercial.shopping_mall,commercial.marketplace,commercial.gift_and_souvenir",
    "market": "commercial.marketplace",
    "souvenir": "commercial.gift_and_souvenir",
    "nightlife": "catering.bar,catering.pub,adult.nightclub",
    "night": "catering.bar,catering.pub,adult.nightclub",
    "club": "adult.nightclub",
    "bar": "catering.bar,catering.pub",
    "temple": "religion.place_of_worship",
    "religio": "religion.place_of_worship",
    "spiritual": "religion.place_of_worship",
    "church": "religion.place_of_worship",
    "mosque": "religion.place_of_worship",
    "pilgrim": "religion.place_of_worship",
    "adventure": "activity,sport,entertainment.water_park,entertainment.theme_park",
    "sport": "sport,activity",
    "water": "entertainment.water_park,sport",
    "theme park": "entertainment.theme_park,entertainment.water_park",
    "famil": "entertainment.theme_park,entertainment.water_park,leisure.park",
    "kids": "entertainment.theme_park,entertainment.water_park,leisure.park",
}

# Interests that only steer the food search (they need no sight category).
_FOOD_KEYWORDS = ("food", "eat", "cuisine", "seafood", "foodie", "dining", "restaurant", "cafe", "coffee")
_STREET_FOOD_CATEGORIES = "catering.restaurant,catering.cafe,catering.fast_food"

# Friendly labels for `Place.category`, longest matching prefix wins.
_CATEGORY_LABELS: dict[str, str] = {
    "catering.restaurant": "restaurant",
    "catering.cafe": "cafe",
    "catering.fast_food": "fast food",
    "catering.bar": "bar",
    "catering.pub": "pub",
    "adult.nightclub": "nightclub",
    "beach": "beach",
    "heritage": "heritage site",
    "building.historic": "historic building",
    "tourism.sights.fort": "fort",
    "tourism.sights.castle": "castle",
    "tourism.sights.ruines": "ruins",
    "tourism.sights.archaeological_site": "archaeological site",
    "tourism.sights.memorial": "monument",
    "tourism.attraction.viewpoint": "viewpoint",
    "tourism.attraction.artwork": "artwork",
    "entertainment.museum": "museum",
    "entertainment.culture": "cultural venue",
    "entertainment.theme_park": "theme park",
    "entertainment.water_park": "water park",
    "leisure.park": "park",
    "natural.water": "water",
    "natural.forest": "forest",
    "natural.mountain": "mountain",
    "national_park": "national park",
    "commercial.shopping_mall": "shopping mall",
    "commercial.marketplace": "market",
    "commercial.gift_and_souvenir": "souvenir shop",
    "sport": "sports",
    "activity": "activity",
}
_RELIGION_LABELS = {
    "hinduism": "temple",
    "buddhism": "temple",
    "jainism": "temple",
    "sikhism": "gurdwara",
    "christianity": "church",
    "islam": "mosque",
    "judaism": "synagogue",
}


def food_categories(interests: list[str]) -> str:
    """Restaurants and cafes, plus fast food when the user likes street food."""
    text = " ".join(i.lower() for i in interests)
    if "street" in text or "snack" in text or "fast" in text:
        return _STREET_FOOD_CATEGORIES
    return FOOD_CATEGORIES


def _interest_matches(text: str, words: list[str], keyword: str) -> bool:
    """Whole-word matching, so "seafood" is not "sea" and "comfort" is not "fort".

    Keywords of up to three letters must be a word on their own (or its plural);
    longer ones are stems and match any word that starts with them ("histor"
    matches "history" and "historic"). Phrases are matched as substrings.
    """
    if " " in keyword:
        return keyword in text
    if len(keyword) <= 3:
        return any(w in (keyword, keyword + "s", keyword + "es") for w in words)
    return any(w.startswith(keyword) for w in words)


def sight_category_groups(interests: list[str]) -> list[str]:
    """Category strings to search for sights, one group per matched interest.

    Unknown or food-only interests contribute nothing; when nothing maps, the
    result is the single default group so a trip form with no interests still
    gets sights. Groups are de-duplicated and capped so a long interest list
    cannot fan out into a burst of requests.
    """
    groups: list[str] = []
    for interest in interests:
        text = interest.lower().strip()
        if not text:
            continue
        words = re.findall(r"[a-z]+", text)
        for keyword, categories in INTEREST_CATEGORIES.items():
            if categories not in groups and _interest_matches(text, words, keyword):
                groups.append(categories)
    if not groups:
        return [DEFAULT_SIGHT_CATEGORIES]
    return groups[:MAX_SIGHT_GROUPS]


def category_label(categories: list[str]) -> str:
    """The most specific friendly name for a Geoapify category list."""
    best_key, best_label = "", ""
    for category in categories:
        for key, label in _CATEGORY_LABELS.items():
            if (category == key or category.startswith(key + ".")) and len(key) > len(best_key):
                best_key, best_label = key, label
    if best_label:
        return best_label
    for category in reversed(categories):  # most specific first
        if category.startswith("religion"):
            last = category.split(".")[-1]
            return _RELIGION_LABELS.get(last, "place of worship")
    if categories:
        return categories[-1].split(".")[-1].replace("_", " ")
    return "place"


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> int:
    radius = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return int(2 * radius * math.asin(math.sqrt(a)))


def osm_map_url(lat: float, lon: float, osm_type: str | None = None, osm_id: Any = None) -> str:
    """A browsable OpenStreetMap link; the object page when the OSM id is known."""
    kinds = {"n": "node", "w": "way", "r": "relation"}
    if osm_type in kinds and osm_id:
        return f"https://www.openstreetmap.org/{kinds[osm_type]}/{osm_id}"
    return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map={17}/{lat}/{lon}"


def _normalise_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def feature_to_place(
    feature: dict[str, Any], kind: str, origin: tuple[float, float]
) -> Place | None:
    """One GeoJSON feature -> Place, or None when it cannot be used (no name)."""
    props = feature.get("properties") or {}
    name = (props.get("name") or "").strip()
    if not name:
        return None
    lat, lon = props.get("lat"), props.get("lon")
    if lat is None or lon is None:
        coords = (feature.get("geometry") or {}).get("coordinates") or []
        if len(coords) == 2:
            lon, lat = coords
    if lat is None or lon is None:
        return None
    lat, lon = float(lat), float(lon)

    distance = props.get("distance")
    distance_m = int(distance) if isinstance(distance, (int, float)) else haversine_m(
        origin[0], origin[1], lat, lon
    )
    raw = (props.get("datasource") or {}).get("raw") or {}
    address = props.get("address_line2") or props.get("formatted") or ""
    # `formatted` repeats the name first; trim it so the address reads as one.
    if address.startswith(name + ", "):
        address = address[len(name) + 2 :]
    catering = props.get("catering") or {}
    cuisine = catering.get("cuisine") or raw.get("cuisine") or ""
    website = props.get("website") or (props.get("contact") or {}).get("website") or raw.get("website") or ""

    return Place(
        place_id=str(props.get("place_id") or f"{name}-{lat}-{lon}"),
        name=name,
        kind=kind,
        category=category_label(list(props.get("categories") or [])),
        address=address,
        lat=lat,
        lon=lon,
        cuisine=str(cuisine).replace(";", ", ").replace("_", " "),
        website=str(website),
        map_url=osm_map_url(lat, lon, raw.get("osm_type"), raw.get("osm_id")),
        distance_m=distance_m,
    )


def merge_places(batches: list[list[Place]], limit: int) -> list[Place]:
    """De-duplicate, then interleave batches nearest-first so each interest shows.

    Taking the globally nearest `limit` places would let the densest category
    (bars, shops) crowd out the others, so the result takes turns across the
    per-interest batches and is finally sorted by distance for display.
    """
    seen_ids: set[str] = set()
    seen_names: set[tuple[str, str]] = set()
    cleaned: list[list[Place]] = []
    for batch in batches:
        mine: list[Place] = []
        for place in sorted(batch, key=lambda p: p.distance_m if p.distance_m is not None else 10**9):
            key = (_normalise_name(place.name), place.category)
            if place.place_id in seen_ids or key in seen_names:
                continue
            seen_ids.add(place.place_id)
            seen_names.add(key)
            mine.append(place)
        cleaned.append(mine)

    picked: list[Place] = []
    index = 0
    while len(picked) < limit and any(index < len(b) for b in cleaned):
        for batch in cleaned:
            if index < len(batch) and len(picked) < limit:
                picked.append(batch[index])
        index += 1
    return sorted(picked, key=lambda p: p.distance_m if p.distance_m is not None else 10**9)


class GeoapifyPlaces:
    name = "geoapify"

    def __init__(
        self,
        api_key: str | None = None,
        client: httpx.AsyncClient | None = None,
        *,
        timeout: float = DEFAULT_TIMEOUT_S,
        backoff: float = DEFAULT_BACKOFF_S,
        min_interval: float = MIN_INTERVAL_S,
    ) -> None:
        self._key = api_key if api_key is not None else get_settings().geoapify_api_key
        self._http = OwnedClient(client)
        self._timeout = timeout
        self._backoff = backoff
        self._spacer = Spacer(min_interval)

    def available(self) -> bool:
        return bool(self._key)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _query(
        self, categories: str, lat: float, lon: float, radius_m: int, limit: int
    ) -> tuple[list[dict[str, Any]] | None, str | None]:
        """Features for one category group, or (None, warning)."""
        params = {
            "categories": categories,
            "filter": f"circle:{lon},{lat},{radius_m}",
            "bias": f"proximity:{lon},{lat}",
            "limit": limit,
            "apiKey": self._key,
        }
        await self._spacer.wait()
        result = await send(
            self._http.get(),
            "GET",
            PLACES_URL,
            provider=self.name,
            secrets=(self._key,),
            params=params,
            timeout=self._timeout,
            backoff=self._backoff,
        )
        if not result.ok:
            return None, error_message(result, self._key)
        features = (result.data or {}).get("features") if isinstance(result.data, dict) else None
        if not isinstance(features, list):
            return None, "unexpected response shape (no 'features')"
        return features, None

    async def nearby(
        self,
        lat: float,
        lon: float,
        interests: list[str],
        limit_food: int = 8,
        limit_sights: int = 12,
        radius_m: int = 15000,
    ) -> ProviderResponse:
        if not self.available():
            return ProviderResponse(
                ok=False, warnings=["Geoapify is not configured (GEOAPIFY_API_KEY is empty)."]
            )

        interests = [i for i in (interests or []) if isinstance(i, str)]
        origin = (lat, lon)
        warnings: list[str] = []
        raw: dict[str, Any] = {"attribution": ATTRIBUTION}

        # Ask for extra: unnamed and duplicate entries are dropped afterwards.
        food_feats, food_warn = await self._query(
            food_categories(interests), lat, lon, radius_m, max(limit_food * 3, 20)
        )
        if food_warn:
            warnings.append(f"Restaurant search failed: {redact(food_warn, self._key)}")

        sight_batches: list[list[Place]] = []
        groups = sight_category_groups(interests)
        for categories in groups:
            feats, warn = await self._query(
                categories, lat, lon, radius_m, max(limit_sights * 2, 20)
            )
            if feats is None:
                warnings.append(f"Sight search failed: {warn}")
                continue
            sight_batches.append(
                [p for f in feats if (p := feature_to_place(f, "sight", origin))]
            )

        # Top up with the general sights when the interests found too few.
        if (
            sight_batches
            and DEFAULT_SIGHT_CATEGORIES not in groups
            and sum(len(b) for b in sight_batches) < limit_sights
        ):
            feats, _warn = await self._query(
                DEFAULT_SIGHT_CATEGORIES, lat, lon, radius_m, max(limit_sights * 2, 20)
            )
            if feats:
                sight_batches.append(
                    [p for f in feats if (p := feature_to_place(f, "sight", origin))]
                )

        food: list[Place] = []
        if food_feats is not None:
            food = merge_places(
                [[p for f in food_feats if (p := feature_to_place(f, "food", origin))]],
                limit_food,
            )
        sights = merge_places(sight_batches, limit_sights)

        if food_feats is None and not sights:
            return ProviderResponse(ok=False, warnings=warnings, raw=raw)
        if not food and not sights:
            warnings.append("No named restaurants or sights were found near this location.")
            return ProviderResponse(ok=False, warnings=warnings, raw=raw)

        raw.update({"food_count": len(food), "sight_count": len(sights)})
        # base.py: `nearby` returns one flat list[Place]; callers split on `kind`.
        return ProviderResponse(
            ok=True,
            data=food + sights,
            warnings=warnings,
            source_url="https://www.openstreetmap.org/copyright",
            raw=raw,
        )
