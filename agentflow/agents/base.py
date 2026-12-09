"""Shared agent types.

The important shape here is `Claim`. Every agent emits claims bound to either
a source number or a deterministic calculation, which is what lets
verification check each one mechanically and the response agent cite rather
than assert. v2 passed agents flattened prose, which is why its verification
checks could never fire.
"""

from dataclasses import dataclass, field
from typing import Any, Callable

from agentflow.agents.schemas import PlanTask


@dataclass(frozen=True)
class Claim:
    """One factual assertion and its evidence.

    `source_number` points at a SourceRef; `calculation` records the
    expression a deterministic tool evaluated. A claim with neither is
    unverified, and must be labelled as such wherever it surfaces.
    """

    text: str
    source_number: int | None = None
    calculation: str | None = None
    verified: bool | None = None


@dataclass(frozen=True)
class SourceRef:
    source_number: int
    title: str
    url: str

    def to_dict(self) -> dict:
        return {
            "source_number": self.source_number,
            "title": self.title,
            "url": self.url,
        }


def to_storable(value: Any) -> Any:
    """Convert an agent payload into something MongoDB can encode.

    `AgentResult.data` carries agent-specific payloads — verification's report
    is a dataclass — and a dataclass reaches the driver as an unencodable
    object. A real run found this; no fake-backed test persisted one, because
    the fakes only ever produced None or plain dicts.
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "to_dict") and callable(value.to_dict):
        return to_storable(value.to_dict())
    if isinstance(value, dict):
        return {str(k): to_storable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_storable(v) for v in value]
    return str(value)


@dataclass
class AgentResult:
    status: str = "success"
    summary: str = ""
    claims: list[Claim] = field(default_factory=list)
    sources: list[SourceRef] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    #: Agent-specific payload: the dict of one of the kinds in docs/TRAVEL_CONTRACT.md
    #: section 3, or verification's report.
    data: Any | None = None

    @property
    def ok(self) -> bool:
        return self.status == "success"

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "summary": self.summary,
            "claims": [
                {
                    "text": c.text,
                    "source_number": c.source_number,
                    "calculation": c.calculation,
                    "verified": c.verified,
                }
                for c in self.claims
            ],
            "sources": [s.to_dict() for s in self.sources],
            "warnings": list(self.warnings),
            "data": to_storable(self.data),
        }


@dataclass
class AgentContext:
    """Everything one task's agent is allowed to see.

    The providers are injected rather than discovered so a test can never reach
    the real internet by accident, and so a run could use a different provider
    set without touching agent code.
    """

    task: PlanTask
    user_request: str
    db: Any
    router: Any
    dependency_results: dict[int, AgentResult] = field(default_factory=dict)
    approvals: Any | None = None
    #: The id of the trip this run is building.
    workflow_id: str | None = None
    #: The travel providers (`TravelProviders`) this run may use. Injected, never global.
    travel: Any | None = None
    #: The account that started the run; booking uses their name and email.
    user_id: str | None = None
    #: Every task finished so far, not just direct dependencies. Travel's
    #: itinerary task depends on 2, 3 and 4, not on intake (task 1), yet needs
    #: the trip; `dependency_results` deliberately stays direct-only.
    upstream_results: dict[int, AgentResult] = field(default_factory=dict)
    #: Returns True once the user has cancelled the run. Lets an agent about to
    #: do something irreversible, like booking, check first.
    is_cancelled: Callable[[], bool] | None = None

    def cancelled(self) -> bool:
        return bool(self.is_cancelled and self.is_cancelled())

    def dependency_sources(self) -> list[SourceRef]:
        """Every source cited by this task's dependencies, de-duplicated."""
        seen: dict[int, SourceRef] = {}
        for result in self.dependency_results.values():
            for source in result.sources:
                seen.setdefault(source.source_number, source)
        return [seen[n] for n in sorted(seen)]
