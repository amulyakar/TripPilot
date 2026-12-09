"""A minimal async collection double.

Only what the unit tests exercise: recording inserts and updates so a caller's
write behaviour can be asserted without a running mongod. Anything needing
real query semantics, indexes or atomicity belongs in an integration test
against the actual database.
"""

from typing import Any


class FakeCollection:
    def __init__(self, name: str) -> None:
        self.name = name
        self.docs: list[dict] = []
        self.updates: list[tuple[dict, dict]] = []

    async def insert_one(self, doc: dict) -> Any:
        self.docs.append(doc)

        class _Result:
            inserted_id = f"{self.name}-{len(self.docs)}"

        return _Result()

    async def update_one(self, flt: dict, update: dict, **_kwargs) -> Any:
        self.updates.append((flt, update))

        class _Result:
            modified_count = 1

        return _Result()

    async def count_documents(self, flt: dict) -> int:
        if not flt:
            return len(self.docs)
        return sum(
            1 for d in self.docs if all(d.get(k) == v for k, v in flt.items())
        )

    async def find_one(self, flt: dict) -> dict | None:
        for doc in self.docs:
            if all(doc.get(k) == v for k, v in flt.items()):
                return doc
        return None


class FakeDb:
    """Attribute access mints collections on demand, like a real database."""

    def __init__(self) -> None:
        self._collections: dict[str, FakeCollection] = {}

    def __getattr__(self, name: str) -> FakeCollection:
        if name.startswith("_"):
            raise AttributeError(name)
        if name not in self._collections:
            self._collections[name] = FakeCollection(name)
        return self._collections[name]

    def __getitem__(self, name: str) -> FakeCollection:
        return getattr(self, name)
