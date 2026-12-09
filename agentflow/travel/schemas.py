"""Strict JSON schemas for the two travel model calls.

Groq's strict mode needs `additionalProperties: false` and every property in
`required`, so optional values are `["type", "null"]` rather than omitted.
Whatever comes back is still validated in code: a schema guarantees shape, not
truth.
"""

from __future__ import annotations

TRIP_INTAKE_SCHEMA: dict = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "origin_city",
        "origin_iata",
        "destination_city",
        "destination_iata",
        "depart_date",
        "return_date",
        "travellers",
        "budget",
        "currency",
        "interests",
        "style",
    ],
    "properties": {
        "origin_city": {"type": ["string", "null"]},
        "origin_iata": {"type": ["string", "null"]},
        "destination_city": {"type": ["string", "null"]},
        "destination_iata": {"type": ["string", "null"]},
        "depart_date": {"type": ["string", "null"]},
        "return_date": {"type": ["string", "null"]},
        "travellers": {"type": ["integer", "null"]},
        "budget": {"type": ["number", "null"]},
        "currency": {"type": ["string", "null"]},
        "interests": {"type": "array", "items": {"type": "string"}},
        # cheapest | balanced | luxury, or null when the request does not say.
        "style": {"type": ["string", "null"]},
    },
}

ITINERARY_DAYS_SCHEMA: dict = {
    "type": "object",
    "additionalProperties": False,
    "required": ["days", "notes"],
    "properties": {
        "days": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["day", "title", "items"],
                "properties": {
                    "day": {"type": "integer"},
                    "title": {"type": "string"},
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["slot", "kind", "title", "note", "place_index"],
                            "properties": {
                                "slot": {
                                    "type": "string",
                                    "enum": ["morning", "afternoon", "evening"],
                                },
                                "kind": {
                                    "type": "string",
                                    "enum": ["sight", "food", "free"],
                                },
                                "title": {"type": "string"},
                                "note": {"type": "string"},
                                "place_index": {"type": ["integer", "null"]},
                            },
                        },
                    },
                },
            },
        },
        "notes": {"type": "array", "items": {"type": "string"}},
    },
}
