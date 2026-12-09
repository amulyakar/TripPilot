"""`run_steps`: one document per step of a planning run, in the planner database.

A run (`runs`) walks eight steps in a fixed order. Each step has a document of its own so a
step can be updated on its own (a single-document write, which is all a standalone mongod
gives us) without rewriting the run, and so "which step is slow or fails" is a query rather
than an array to dig through.

What a step records is how the work went, not what the work was: its key, its place in the
order, its status, how many attempts it took, when it started and finished, a short note,
the warnings it raised and, if it failed, a short error. It holds no tokens, no model names,
no prompts, no claims and no tool logs (docs/DATABASE.md).

`user_id` and `trip_id` are copied from the run so that a step can be authorised and listed
by trip without first reading its run.
"""

from __future__ import annotations

from agentflow.db.schema._base import (
    DATE,
    INT,
    STRING,
    CollectionSpec,
    IndexSpec,
    enum,
    nullable,
    obj,
)

#: The eight planning steps, in the order they run.
STEP_KEYS = (
    "understand",
    "flights",
    "hotels",
    "places",
    "itinerary",
    "booking",
    "verification",
    "answer",
)

STEP_STATUSES = ("pending", "running", "retrying", "done", "failed", "skipped")

#: A whole number of at least zero (attempts, durations, counts).
COUNT = {"bsonType": ["int", "long"], "minimum": 0}

#: The position of a step in its run, counted from 1.
ORDER = {"bsonType": ["int", "long"], "minimum": 1}

VALIDATOR = obj(
    ["run_id", "trip_id", "user_id", "key", "order", "status"],
    {
        "schema_version": INT,
        "run_id": STRING,
        "trip_id": STRING,
        "user_id": STRING,
        "key": enum(*STEP_KEYS),
        "order": ORDER,
        # The traveller-facing name of the step. It is built from the request ("Search flights
        # DEL to GOI"), so it cannot be derived from `key` alone.
        "label": STRING,
        "status": enum(*STEP_STATUSES),
        "attempts": COUNT,
        "started_at": nullable(DATE),
        "finished_at": nullable(DATE),
        "duration_ms": nullable(COUNT),
        "note": nullable(STRING),
        "warnings": {"bsonType": "array", "items": STRING},
        "error": nullable(STRING),
    },
)

SPEC = CollectionSpec(
    name="run_steps",
    database="planner",
    description="One document per step of a planning run: key, order, status, attempts, timings, note, warnings, error.",
    validator=VALIDATOR,
    indexes=(
        IndexSpec(
            "run_steps_run_key",
            (("run_id", 1), ("key", 1)),
            unique=True,
            why="A run has each step once; the database refuses a second 'flights' step for the same run.",
        ),
        IndexSpec(
            "run_steps_run_order",
            (("run_id", 1), ("order", 1)),
            why="A run's steps in the order they run: the progress view and the run timeline.",
        ),
        IndexSpec(
            "run_steps_trip",
            (("trip_id", 1), ("run_id", 1), ("order", 1)),
            why="All steps of a trip across its runs, without reading the runs first.",
        ),
    ),
)
