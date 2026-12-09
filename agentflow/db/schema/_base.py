"""Declarative collection specs: one object per collection, holding its purpose,
its `$jsonSchema` validator and its indexes.

The database structure lives in code, in one reviewable place, instead of being
scattered over `create_index` calls. `ensure_collection` is idempotent: running it
against an existing database brings the validator and the indexes up to date.

Conventions (see docs/DATABASE.md):
  * every document carries `schema_version` (2 for this layout) and UTC datetimes;
  * the validator checks the top level (required fields, types, enums), not every
    nested field: nested provider payloads stay flexible on purpose;
  * validators run in `moderate` mode with action `error`, so a malformed write is
    refused while documents that already existed are left alone.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pymongo.errors import OperationFailure

from agentflow.db.layout import DATABASE_ROLES

SCHEMA_VERSION = 2

# MongoDB error codes for "same name, different options or keys".
_INDEX_CONFLICT_CODES = {85, 86}


@dataclass(frozen=True)
class IndexSpec:
    name: str
    #: ((field, direction), ...). Direction is 1, -1, "2dsphere" or "text".
    keys: tuple[tuple[str, Any], ...]
    unique: bool = False
    sparse: bool = False
    #: partialFilterExpression, e.g. {"revoked_at": None}
    partial: dict[str, Any] | None = None
    #: expireAfterSeconds. 0 means "expire at the datetime stored in the field".
    ttl_seconds: int | None = None
    #: One line on why the index exists. Shown in docs and in `init_db`.
    why: str = ""

    def to_kwargs(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"name": self.name}
        if self.unique:
            kwargs["unique"] = True
        if self.sparse:
            kwargs["sparse"] = True
        if self.partial is not None:
            kwargs["partialFilterExpression"] = self.partial
        if self.ttl_seconds is not None:
            kwargs["expireAfterSeconds"] = self.ttl_seconds
        return kwargs


@dataclass(frozen=True)
class CollectionSpec:
    name: str
    description: str
    #: The `$jsonSchema` body (not wrapped). None means no validation.
    validator: dict[str, Any] | None = None
    indexes: tuple[IndexSpec, ...] = ()
    #: Which of the three databases holds the collection: `users`, `travel` or `planner`
    #: (agentflow/db/layout.py). Every spec must declare one: `load_specs` refuses a spec that
    #: does not. The default only lets a spec be built before it is assigned.
    database: str | None = None

    def __post_init__(self) -> None:
        if self.database is not None and self.database not in DATABASE_ROLES:
            raise ValueError(
                f"collection {self.name!r} declares database {self.database!r}; "
                f"it must be one of {', '.join(DATABASE_ROLES)}"
            )


def _database_for(db: Any, spec: CollectionSpec) -> Any:
    """The database `spec` lives in: the facade picks it by role; a plain database is itself."""
    from agentflow.db.client import TripPilotDB  # local: client imports the schema lazily too

    # Not `getattr(db, "databases")`: a plain MongoDB database turns any attribute into a
    # collection, so that would never be None.
    if not isinstance(db, TripPilotDB):
        return db
    if spec.database is None:
        raise ValueError(f"collection {spec.name!r} does not declare which database it belongs to")
    return db.databases[spec.database]


async def ensure_collection(db: Any, spec: CollectionSpec, *, validate: bool = True) -> dict[str, Any]:
    """Create the collection if needed, apply its validator, and create its indexes.

    `db` is the application's `TripPilotDB` (the collection is created in the database its
    spec declares) or one plain MongoDB database (the collection is created there: used for
    a database of the previous single-database layout). Safe to call repeatedly. Returns
    `{"collection", "database", "created", "indexes"}`.
    """
    db = _database_for(db, spec)
    existing = set(await db.list_collection_names())
    created = spec.name not in existing
    options: dict[str, Any] = {}
    if spec.validator and validate:
        options = {
            "validator": {"$jsonSchema": spec.validator},
            "validationLevel": "moderate",
            "validationAction": "error",
        }

    if created:
        await db.create_collection(spec.name, **options)
    elif options:
        await db.command("collMod", spec.name, **options)

    collection = db[spec.name]
    names: list[str] = []
    for index in spec.indexes:
        try:
            await collection.create_index(list(index.keys), **index.to_kwargs())
        except OperationFailure as exc:
            if exc.code not in _INDEX_CONFLICT_CODES:
                raise
            # Either the index exists under this name with different options (a TTL
            # or a filter changed), or the same keys exist under a different name
            # (an old layout). Drop whichever conflicts, then rebuild, so the spec
            # stays the single source of truth.
            wanted = [tuple(key) for key in index.keys]
            for existing_name, info in (await collection.index_information()).items():
                if existing_name == "_id_":
                    continue
                same_keys = [tuple(key) for key in info.get("key", [])] == wanted
                if existing_name == index.name or same_keys:
                    await collection.drop_index(existing_name)
            await collection.create_index(list(index.keys), **index.to_kwargs())
        names.append(index.name)
    return {
        "collection": spec.name,
        "database": spec.database,
        "database_name": db.name,
        "created": created,
        "indexes": names,
    }


# --- small helpers for writing validators -------------------------------------------------


def obj(required: list[str], properties: dict[str, Any], *, extra: bool = True) -> dict[str, Any]:
    """A `$jsonSchema` object node. Extra fields are allowed unless `extra=False`."""
    node: dict[str, Any] = {"bsonType": "object", "properties": properties}
    if required:
        # MongoDB refuses an empty `required` array, so it is only emitted when used.
        node["required"] = required
    if not extra:
        node["additionalProperties"] = False
    return node


STRING = {"bsonType": "string"}
DATE = {"bsonType": "date"}
BOOL = {"bsonType": "bool"}
INT = {"bsonType": ["int", "long"]}
NUMBER = {"bsonType": ["int", "long", "double", "decimal"]}
OBJECT_ID = {"bsonType": "objectId"}


def enum(*values: str) -> dict[str, Any]:
    return {"bsonType": "string", "enum": list(values)}


def nullable(node: dict[str, Any]) -> dict[str, Any]:
    """Allow null as well as the given type."""
    bson = node["bsonType"]
    kinds = list(bson) if isinstance(bson, list) else [bson]
    return {**node, "bsonType": [*kinds, "null"]}
