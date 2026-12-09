"""`destinations`: curated cities, the reference data behind the trip form. See docs/DATABASE.md 4.5.

Coordinates, country codes, time zones and airport codes in the seed
(`agentflow/travel/data/destinations.json`) were verified against Open-Meteo geocoding
and Duffel place suggestions; they are not typed from memory.
"""

from __future__ import annotations

from agentflow.db.schema._base import DATE, INT, NUMBER, STRING, CollectionSpec, IndexSpec, enum, nullable, obj

_COUNTRY = obj(
    ["name", "code"],
    {
        "name": STRING,
        "code": {"bsonType": "string", "pattern": "^[A-Z]{2}$"},
    },
)

_AIRPORT = obj(
    ["iata"],
    {
        "iata": {"bsonType": "string", "pattern": "^[A-Z]{3}$"},
        "name": STRING,
    },
)

_LOCATION = obj(
    ["type", "coordinates"],
    {
        "type": enum("Point"),
        "coordinates": {
            "bsonType": "array",
            "items": NUMBER,
            "minItems": 2,
            "maxItems": 2,
        },
    },
)

VALIDATOR = obj(
    ["slug", "name", "country", "location", "created_at"],
    {
        "schema_version": INT,
        "slug": {"bsonType": "string", "pattern": "^[a-z0-9]+(-[a-z0-9]+)*$"},
        "name": STRING,
        "aliases": {"bsonType": "array", "items": STRING},
        "country": _COUNTRY,
        "region": nullable(STRING),
        "airports": {"bsonType": "array", "items": _AIRPORT},
        "location": _LOCATION,
        "timezone": STRING,
        "tags": {"bsonType": "array", "items": STRING},
        "popular_rank": INT,
        "source": STRING,
        "created_at": DATE,
        "updated_at": DATE,
    },
)

SPEC = CollectionSpec(
    name="destinations",
    database="travel",
    description="About 40 curated cities with IATA codes, coordinates, aliases and tags (reference data).",
    validator=VALIDATOR,
    indexes=(
        IndexSpec(
            "destinations_slug",
            (("slug", 1),),
            unique=True,
            why="The seed upserts by slug, and a destination is addressed by it.",
        ),
        IndexSpec(
            "destinations_aliases",
            (("aliases", 1),),
            why="Resolving a typed name such as 'Bombay' or 'Panjim' to its destination.",
        ),
        IndexSpec(
            "destinations_text",
            (("name", "text"), ("aliases", "text")),
            why="Word search over names and aliases for the trip form's suggestions.",
        ),
        IndexSpec(
            "destinations_geo",
            (("location", "2dsphere"),),
            why="'Destinations near this point' for the geocoder and nearby suggestions.",
        ),
        IndexSpec(
            "destinations_popular",
            (("popular_rank", 1),),
            sparse=True,
            why="The popular list shown before the traveller types anything; only ranked cities are indexed.",
        ),
    ),
)
