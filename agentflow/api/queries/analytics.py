"""Travel analytics for one traveller, computed by MongoDB.

One aggregation per request: a `$match` on the caller's id (so there is no code
path that could total another traveller's trips) followed by a `$facet` that
runs the independent summaries side by side. Nothing is computed by loading
trips into Python.

What is counted is travel: trips, how far each got, what was budgeted and
planned, where and with what interests. There are no tokens, models or costs in
this response because none are recorded (docs/DATABASE.md section 2).

Two choices worth knowing:

* `booking_rate` is `booked / (planned + booked + partially_booked)`: of the
  trips that got as far as a plan, how many ended up booked. A trip that failed
  before it had a plan says nothing about booking, so it is left out.
* Money is never added across currencies. `money` has one row per currency, and
  the averages under `avg` are for the traveller's most-used currency, named in
  `avg.currency`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

#: Statuses a trip has when it got as far as a plan.
REACHED_PLAN = ("planned", "booked", "partially_booked")

TIMELINE_DAYS = 30
TOP_N = 5
TOP_INTERESTS = 8


def _facets(since: datetime) -> dict[str, list[dict]]:
    reached = {"$in": ["$status", list(REACHED_PLAN)]}
    return {
        "by_status": [{"$group": {"_id": "$status", "n": {"$sum": 1}}}],
        "currencies": [
            {"$match": {"request.budget.amount": {"$gt": 0}}},
            {
                "$group": {
                    "_id": {"$ifNull": ["$request.budget.currency", "INR"]},
                    "trips": {"$sum": 1},
                    "avg_budget": {"$avg": "$request.budget.amount"},
                    "avg_spent": {"$avg": "$headline.spent"},
                    "reached": {"$sum": {"$cond": [reached, 1, 0]}},
                    "budgeted": {
                        "$sum": {"$cond": [reached, "$request.budget.amount", 0]}
                    },
                    "planned_spend": {
                        "$sum": {"$cond": [reached, {"$ifNull": ["$headline.spent", 0]}, 0]}
                    },
                }
            },
        ],
        "averages": [
            {
                "$group": {
                    "_id": None,
                    "nights": {"$avg": "$request.nights"},
                    "travellers": {"$avg": "$request.travellers"},
                }
            }
        ],
        "destinations": [
            {"$match": {"request.destination.city": {"$nin": [None, ""]}}},
            {
                "$group": {
                    "_id": {
                        "city": "$request.destination.city",
                        "country_code": "$request.destination.country_code",
                    },
                    "trips": {"$sum": 1},
                }
            },
            {"$sort": {"trips": -1, "_id.city": 1}},
            {"$limit": TOP_N},
        ],
        "routes": [
            {
                "$match": {
                    "request.origin.city": {"$nin": [None, ""]},
                    "request.destination.city": {"$nin": [None, ""]},
                }
            },
            {
                "$group": {
                    "_id": {
                        "from": "$request.origin.city",
                        "to": "$request.destination.city",
                    },
                    "trips": {"$sum": 1},
                }
            },
            {"$sort": {"trips": -1, "_id.from": 1, "_id.to": 1}},
            {"$limit": TOP_N},
        ],
        "interests": [
            {
                "$project": {
                    # Lower-cased and de-duplicated per trip, so "Beaches" and
                    # "beaches" are one interest and a trip counts once for it.
                    "names": {
                        "$setUnion": [
                            {
                                "$map": {
                                    "input": {
                                        "$cond": [
                                            {"$isArray": "$request.interests"},
                                            "$request.interests",
                                            [],
                                        ]
                                    },
                                    "as": "interest",
                                    "in": {
                                        "$cond": [
                                            {"$eq": [{"$type": "$$interest"}, "string"]},
                                            {"$toLower": {"$trim": {"input": "$$interest"}}},
                                            "",
                                        ]
                                    },
                                }
                            },
                            [],
                        ]
                    }
                }
            },
            {"$unwind": "$names"},
            {"$match": {"names": {"$ne": ""}}},
            {"$group": {"_id": "$names", "trips": {"$sum": 1}}},
            {"$sort": {"trips": -1, "_id": 1}},
            {"$limit": TOP_INTERESTS},
        ],
        "per_day": [
            {"$match": {"created_at": {"$gte": since}}},
            {
                "$group": {
                    "_id": {"$dateToString": {"format": "%Y-%m-%d", "date": "$created_at"}},
                    "trips": {"$sum": 1},
                }
            },
            {"$sort": {"_id": 1}},
        ],
    }


def _round(value: Any, places: int = 1) -> float | int:
    if value is None:
        return 0
    rounded = round(float(value), places)
    return int(rounded) if rounded.is_integer() else rounded


def _shape(facets: dict[str, list[dict]]) -> dict:
    by_status = {row["_id"]: int(row["n"]) for row in facets["by_status"] if row["_id"]}
    total = sum(by_status.values())
    reached = sum(by_status.get(s, 0) for s in REACHED_PLAN)
    booked = by_status.get("booked", 0)

    currencies = facets["currencies"]
    # Averages are for the currency this traveller plans in most; a tie goes to
    # the larger total, then the code, so the answer is stable.
    main = max(
        currencies,
        key=lambda row: (row["trips"], row["budgeted"], row["_id"]),
        default=None,
    )
    averages = {**(facets["averages"][0] if facets["averages"] else {})}
    # How long planning took comes from the planner database (the runs), not from the trips.
    averages["planning_ms"] = (facets.get("planning") or [{}])[0].get("planning_ms")

    return {
        "trips": total,
        "booked": booked,
        "partially_booked": by_status.get("partially_booked", 0),
        "planned": by_status.get("planned", 0),
        "failed": by_status.get("failed", 0),
        "booking_rate": round(booked / reached, 3) if reached else 0,
        "avg": {
            "currency": main["_id"] if main else None,
            "budget": _round(main["avg_budget"], 2) if main else 0,
            "spent": _round(main["avg_spent"], 2) if main else 0,
            "nights": _round(averages.get("nights")),
            "travellers": _round(averages.get("travellers")),
            "planning_seconds": _round(
                averages["planning_ms"] / 1000 if averages.get("planning_ms") is not None else None
            ),
        },
        "money": [
            {
                "currency": row["_id"],
                "budgeted": _round(row["budgeted"], 2),
                "planned_spend": _round(row["planned_spend"], 2),
            }
            for row in sorted(currencies, key=lambda r: (-r["budgeted"], r["_id"]))
            if row["reached"]
        ],
        "top_destinations": [
            {
                "city": row["_id"]["city"],
                "country_code": row["_id"].get("country_code"),
                "trips": int(row["trips"]),
            }
            for row in facets["destinations"]
        ],
        "top_routes": [
            {"from": row["_id"]["from"], "to": row["_id"]["to"], "trips": int(row["trips"])}
            for row in facets["routes"]
        ],
        "interests": [
            {"name": row["_id"].capitalize(), "trips": int(row["trips"])}
            for row in facets["interests"]
        ],
        "trips_per_day": [
            {"date": row["_id"], "trips": int(row["trips"])} for row in facets["per_day"]
        ],
        "status_breakdown": dict(sorted(by_status.items(), key=lambda kv: (-kv[1], kv[0]))),
    }


async def travel_summary(db: Any, user_id: str, *, now: datetime | None = None) -> dict:
    """The analytics response for one traveller (docs/DATABASE.md section 6)."""
    since = (now or datetime.now(UTC)) - timedelta(days=TIMELINE_DAYS)
    pipeline = [
        {"$match": {"user_id": str(user_id)}},
        {"$facet": _facets(since)},
    ]
    cursor = await db.trips.aggregate(pipeline)
    rows = await cursor.to_list(1)
    facets = rows[0] if rows else {name: [] for name in _facets(since)}
    # One more aggregation, on the planner database: the average duration of this traveller's runs.
    timing = await db.runs.aggregate([
        {"$match": {"user_id": str(user_id), "duration_ms": {"$ne": None}}},
        {"$group": {"_id": None, "planning_ms": {"$avg": "$duration_ms"}}},
    ])
    facets["planning"] = await timing.to_list(1)
    return _shape(facets)
