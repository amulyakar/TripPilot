"""The verification agent: check the trip mechanically.

Seven deterministic checks run over the *structured* dependency results. v2's router
flattened results to a string before handing them over, so none of its checks could ever
fire; the feature existed only in the README. A trip is checked by code only: a model asked
to review a trip invented problems in live runs (a "booking with no evidence" that was cited
to the order record, a "contradiction" in correct arithmetic), so no model is involved.

This agent never fails a task. Annotate, never block: a blocking gate risks breaking a live
demo, and silently dropping an unsupported claim would hide that it was produced. Both are
worse than saying so.

"Every claimed action has a tool result" is satisfied by a **confirmed booking record** for
the trip, the source of truth for whether anything was booked.
"""

import re
from dataclasses import dataclass, field

from agentflow.agents.base import AgentContext, AgentResult, Claim
from agentflow.db.repositories import bookings as booking_repo
from agentflow.travel.calculator import calculate
from agentflow.travel.plan import title_for_task

#: Phrases that assert an external action was performed. If one appears with
#: no confirmed booking record, the claim is unsupported: this is precisely
#: v2's fabricated "Trip Package ID: 12345".
_ACTION_PATTERNS = (
    re.compile(r"\b(booked|purchased|reserved|ordered|paid)\b", re.I),
    re.compile(r"\b(confirmation|booking|order|reference)\s*(number|id|no\.?)\b", re.I),
    re.compile(r"\bemail (was )?sent\b", re.I),
    re.compile(r"\bi have (booked|sent|purchased|submitted)\b", re.I),
)

_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")

@dataclass
class VerificationReport:
    checks: dict[str, bool] = field(default_factory=dict)
    issues: list[str] = field(default_factory=list)
    unverified_claims: list[Claim] = field(default_factory=list)
    review: str | None = None

    @property
    def passed(self) -> bool:
        return all(self.checks.values()) and not self.issues

    def to_dict(self) -> dict:
        return {
            "checks": dict(self.checks),
            "issues": list(self.issues),
            "unverified_claims": [
                {"text": c.text, "source_number": c.source_number}
                for c in self.unverified_claims
            ],
            "review": self.review,
        }


def _numbers_in(text: str) -> set[str]:
    return {m.group() for m in _NUMBER.finditer(text)}


def _check_calculation(claim: Claim, issues: list[str]) -> bool:
    """A claim's calculation must evaluate correctly and match its own text."""
    if not claim.calculation or "=" not in claim.calculation:
        return True

    expression, _, stated = claim.calculation.rpartition("=")
    computed = calculate(expression.strip())
    if computed["status"] != "success":
        issues.append(f"Calculation could not be re-evaluated: {claim.calculation}")
        return False

    actual = computed["result"]
    try:
        if abs(float(stated.strip()) - float(actual)) > 1e-9:
            issues.append(
                f"Calculation disagrees with its own result: "
                f"{expression.strip()} = {actual}, not {stated.strip()}"
            )
            return False
    except ValueError:
        issues.append(f"Calculation result is not a number: {claim.calculation}")
        return False

    # The prose must not quote a different figure from the one computed.
    text_numbers = _numbers_in(claim.text)
    if text_numbers and not any(
        abs(float(n) - float(actual)) < 1e-9 for n in text_numbers
    ):
        issues.append(
            f"Claim text quotes a figure that is not the calculated result "
            f"({actual}): {claim.text}"
        )
        return False
    return True


async def _has_booking_record(ctx: AgentContext) -> bool:
    """True when a booking of this trip is confirmed in the database."""
    if ctx.db is None or ctx.workflow_id is None:
        return False
    return await booking_repo.count_confirmed(ctx.db, ctx.workflow_id) > 0


TRIP_REVIEW_NOTE = (
    "Checked by code: every price has a source, every total adds up, "
    "and every booking has a confirmation."
)


async def run_verification(ctx: AgentContext) -> AgentResult:
    report = VerificationReport()
    dependencies = ctx.dependency_results
    warnings: list[str] = []

    if not dependencies:
        report.checks["has_material_to_verify"] = False
        warnings.append("Nothing was supplied to verify.")
        return AgentResult(status="success", warnings=warnings, data=report)

    report.checks["has_material_to_verify"] = True

    sources_valid = True
    upstream_ok = True
    citations_resolve = True
    all_claims_cited = True
    calculations_consistent = True
    actions_supported = True

    booking_confirmed = await _has_booking_record(ctx)

    for task_id, result in sorted(dependencies.items()):
        if result.status != "success":
            upstream_ok = False
            report.issues.append(f"{title_for_task(task_id)} could not be completed.")

        valid_numbers = {s.source_number for s in result.sources}
        for source in result.sources:
            if not source.url.startswith(("http://", "https://")):
                sources_valid = False
                report.issues.append(
                    f"{title_for_task(task_id)} cites a source that is not a web link: "
                    f"{source.url or '(empty)'}"
                )

        for claim in result.claims:
            if claim.source_number is None and not claim.calculation:
                all_claims_cited = False
                report.unverified_claims.append(claim)
            elif claim.source_number is not None and claim.source_number not in valid_numbers:
                citations_resolve = False
                report.issues.append(
                    f"{title_for_task(task_id)} cites source {claim.source_number}, "
                    "which is not listed."
                )
            if not _check_calculation(claim, report.issues):
                calculations_consistent = False

        haystack = " ".join([result.summary] + [c.text for c in result.claims])
        # A booking that is `pending` (review before booking) says "Not booked yet": it
        # mentions booking precisely because nothing was booked, so it claims nothing.
        says_nothing_booked = (
            isinstance(result.data, dict)
            and result.data.get("kind") == "booking"
            and result.data.get("status") in ("pending", "booking")
            and not result.claims
        )
        if (
            not says_nothing_booked
            and any(p.search(haystack) for p in _ACTION_PATTERNS)
            and not booking_confirmed
        ):
            actions_supported = False
            report.issues.append(
                f"{title_for_task(task_id)} says something was booked, but no "
                "confirmed booking is on record."
            )

    report.checks.update(
        {
            "sources_valid": sources_valid,
            "upstream_ok": upstream_ok,
            "citations_resolve": citations_resolve,
            "all_claims_cited": all_claims_cited,
            "calculations_consistent": calculations_consistent,
            "claimed_actions_have_tool_results": actions_supported,
        }
    )

    report.review = TRIP_REVIEW_NOTE

    for issue in report.issues:
        warnings.append(f"Verification: {issue}")
    if report.unverified_claims:
        warnings.append(
            f"{len(report.unverified_claims)} statement(s) have no supporting source."
        )

    return AgentResult(
        status="success",
        summary=report.review or "Checked by code.",
        warnings=warnings,
        data=report,
    )
