"""`runs`: one document per planning run, in the planner database.

Every time a trip is planned (the first plan, or a re-plan) there is one run. It records how
the run went as a whole: which request it worked from, its state, when it started and ended,
how long it took, how its steps ended in numbers, how many warnings it raised and, if it
failed, a short error. The steps themselves are in `run_steps`.

This is where "how was this plan made" lives, apart from the trip the traveller sees
(`trips`, in the travel database). Nothing here is about models, tokens or prompts
(docs/DATABASE.md): a run says what happened, never what the language model was asked.

`trip_id` and `user_id` are hex strings, like everywhere else in the schema. `number` counts
the runs of one trip from 1, so a re-plan of the same trip is run 2.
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
from agentflow.db.schema.run_steps import COUNT, STEP_STATUSES

#: The run's life. `completed_with_errors` = an optional step failed;
#: `completed_with_warnings` = verification found something.
RUN_STATES = (
    "queued",
    "running",
    "completed",
    "completed_with_warnings",
    "completed_with_errors",
    "failed",
    "cancelled",
    "interrupted",
)

#: States in which a run is, or is about to be, executing. Only these are swept on startup.
ACTIVE_STATES = ("queued", "running")

#: States in which a run is over.
TERMINAL_STATES = tuple(s for s in RUN_STATES if s not in ACTIVE_STATES)

#: The keys of `steps_summary`: the number of steps, and how many are in each status.
STEPS_SUMMARY_KEYS = ("total", *STEP_STATUSES)

_STEPS_SUMMARY = obj(
    list(STEPS_SUMMARY_KEYS),
    {key: COUNT for key in STEPS_SUMMARY_KEYS},
)

VALIDATOR = obj(
    ["trip_id", "user_id", "number", "request", "state", "created_at"],
    {
        "schema_version": INT,
        "trip_id": STRING,
        "user_id": STRING,
        "number": {"bsonType": ["int", "long"], "minimum": 1},
        # The sentence the traveller typed, as the run received it.
        "request": STRING,
        "state": enum(*RUN_STATES),
        "started_at": nullable(DATE),
        "finished_at": nullable(DATE),
        "duration_ms": nullable(COUNT),
        "steps_summary": _STEPS_SUMMARY,
        # How many warnings the run raised in total (the text of each is on its step).
        "warning_count": COUNT,
        "error": nullable(STRING),
        "created_at": DATE,
        "updated_at": DATE,
    },
)

SPEC = CollectionSpec(
    name="runs",
    database="planner",
    description="One document per planning run: request, state, timings, step counts, warning count, error.",
    validator=VALIDATOR,
    indexes=(
        IndexSpec(
            "runs_trip_number",
            (("trip_id", 1), ("number", 1)),
            unique=True,
            why="The runs of a trip in order, and the latest one; the database refuses two runs with the same number for a trip.",
        ),
        IndexSpec(
            "runs_user_state",
            (("user_id", 1), ("state", 1), ("created_at", -1)),
            why="My runs, newest first, and filtered by state (failed, interrupted) for the analytics counts.",
        ),
        IndexSpec(
            "runs_active",
            (("state", 1),),
            partial={"state": {"$in": list(ACTIVE_STATES)}},
            why="The startup sweep finds runs still queued or running; the index holds only those, so it stays tiny.",
        ),
    ),
)
