"""The DAG executor.

Written directly against asyncio rather than a graph framework. v2 wrapped a
single-node LangGraph graph around a ThreadPoolExecutor, paying a dependency's
cost without using anything it provides; explainability is a stated goal and
this loop is short enough to read.

Four behaviours matter, and each fixes something v2 got wrong:

* **Timeouts are enforced.** v2's schema carried `timeout_seconds` and nothing
  ever read it, so a wedged task hung the run.
* **Partial failure is tolerated.** An `optional` task that fails is recorded,
  reported to the response agent, and the workflow continues. v2 failed the
  whole workflow on any single task failure.
* **Retries are bounded** with exponential backoff and jitter.
* **Every transition is published, and its travel result is recorded.** Events go to
  the in-memory bus (live stream, plus a bounded history for a browser that reconnects);
  what is persisted is the trip, its itinerary and its bookings, written by the
  `TripRecorder`. Events are not stored in the database.

Resolution, not just completion: an optional failure counts as *resolved* so
dependents may proceed, while a critical failure *blocks* them. That
distinction is what lets the mandatory final response task still run after a
supplementary task dies.

`workflow_id` is the trip's id.
"""

import asyncio
import random
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Callable

from agentflow.agents.base import AgentContext, AgentResult
from agentflow.agents.schemas import Plan, PlanTask
from agentflow.config import get_settings
from agentflow.logging import get_logger
from agentflow.orchestrator import events as ev
from agentflow.orchestrator.dag import ready_tasks, remaining_task_ids
from agentflow.orchestrator.events import Event, EventBus
from agentflow.orchestrator.recorder import TripRecorder, title_for_task

log = get_logger("agentflow.executor")

_BACKOFF_BASE_SECONDS = 0.5
_BACKOFF_CAP_SECONDS = 8.0


def _titles(task_ids) -> str:
    """The steps in `task_ids`, named for a traveller: "Hotels, Flights"."""
    return ", ".join(title_for_task(i) for i in sorted(task_ids))


def default_runners() -> dict[str, Callable]:
    """The eight agents of the trip pipeline (docs/TRAVEL_CONTRACT.md section 1)."""
    from agentflow.agents.booking import run_booking
    from agentflow.agents.flights import run_flights
    from agentflow.agents.hotels import run_hotels
    from agentflow.agents.intake import run_intake
    from agentflow.agents.itinerary import run_itinerary
    from agentflow.agents.places import run_places
    from agentflow.agents.response import run_response
    from agentflow.agents.verification import run_verification

    return {
        "intake_agent": run_intake,
        "flight_agent": run_flights,
        "hotel_agent": run_hotels,
        "places_agent": run_places,
        "itinerary_agent": run_itinerary,
        "booking_agent": run_booking,
        "verification_agent": run_verification,
        "response_agent": run_response,
    }


@dataclass
class WorkflowOutcome:
    status: str
    final_answer: str = ""
    task_results: dict[int, AgentResult] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


class WorkflowExecutor:
    def __init__(
        self,
        db: Any,
        router: Any,
        bus: EventBus | None = None,
        approvals: Any = None,
        runners: dict[str, Callable] | None = None,
        travel: Any = None,
        recorder: TripRecorder | None = None,
    ) -> None:
        settings = get_settings()
        self.db = db
        self.router = router
        self.bus = bus if bus is not None else ev.bus
        self.approvals = approvals
        self.runners = runners if runners is not None else default_runners()
        #: `TravelProviders` the agents may use.
        self.travel = travel
        self.recorder = recorder if recorder is not None else TripRecorder(db)
        self.max_parallel = settings.max_parallel_tasks
        self._cancelled: set[str] = set()
        self._seq: dict[str, int] = {}
        self._emit_locks: dict[str, asyncio.Lock] = {}

    # --- cancellation -------------------------------------------------------

    async def cancel(self, workflow_id: str) -> None:
        self._cancelled.add(str(workflow_id))
        if self.approvals is not None:
            self.approvals.cancel_all(str(workflow_id))

    async def finish_without_running(
        self, workflow_id: str, status: str, reason: str
    ) -> None:
        """Close out a workflow that never reached the executor.

        Planning happens before `run`, so a planner failure used to write
        `failed` to the record and stop there: no `workflow_finished` event
        and no `bus.close`. The SSE stream then emitted keep-alives forever and
        the page showed a spinning "live" run that had already died, with no
        way back except a manual reload. Anything that ends a workflow must end
        its event stream too.
        """
        workflow_id = str(workflow_id)
        await self.recorder.finish_without_running(workflow_id, status, reason)
        await self._emit(
            workflow_id,
            ev.WORKFLOW_FINISHED,
            {"status": status, "warnings": [reason], "totals": {}},
        )
        self._release(workflow_id)

    def _is_cancelled(self, workflow_id: str) -> bool:
        return str(workflow_id) in self._cancelled

    def _release(self, workflow_id: str) -> None:
        """End the stream and forget this run's bookkeeping. The bus keeps its history."""
        self.bus.close(workflow_id)
        self._seq.pop(workflow_id, None)
        self._emit_locks.pop(workflow_id, None)
        self._cancelled.discard(workflow_id)

    # --- events -------------------------------------------------------------

    async def _emit(self, workflow_id: str, event_type: str, payload: dict) -> None:
        # One emit at a time per workflow. Tasks that run in parallel each emit
        # while another is mid-write, so without this an event could be
        # published after a higher-numbered one. The stream route drops any live
        # event whose `seq` is not above the last it sent, which would silently
        # lose, say, a parallel task's "completed" and leave it spinning in the
        # UI. The trip pipeline runs three tasks at once on every request.
        lock = self._emit_locks.setdefault(workflow_id, asyncio.Lock())
        async with lock:
            self._seq[workflow_id] = self._seq.get(workflow_id, 0) + 1
            event = Event(
                workflow_id=str(workflow_id),
                seq=self._seq[workflow_id],
                type=event_type,
                payload=payload,
                ts=datetime.now(UTC),
            )
            self.bus.publish(event)

    # --- single task --------------------------------------------------------

    def _context(
        self,
        task: PlanTask,
        plan: Plan,
        user_request: str,
        user_id: str,
        results: dict[int, AgentResult],
        workflow_id: str,
    ) -> AgentContext:
        return AgentContext(
            task=task,
            user_request=user_request,
            db=self.db,
            router=self.router,
            dependency_results={
                dep: results[dep] for dep in task.depends_on if dep in results
            },
            approvals=self.approvals,
            workflow_id=str(workflow_id),
            travel=self.travel,
            user_id=str(user_id),
            upstream_results=dict(results),
            is_cancelled=lambda: self._is_cancelled(workflow_id),
        )

    async def _run_task(
        self,
        task: PlanTask,
        plan: Plan,
        user_request: str,
        user_id: str,
        results: dict[int, AgentResult],
        workflow_id: str,
    ) -> tuple[AgentResult, int]:
        """Run one task with its retries. Returns the result and the attempts used."""
        runner = self.runners.get(task.assigned_agent)
        if runner is None:
            return (
                AgentResult(
                    status="failed",
                    warnings=["This step is not available."],
                ),
                0,
            )

        attempts = task.max_retries + 1
        last_error = ""

        for attempt in range(1, attempts + 1):
            if self._is_cancelled(workflow_id):
                return AgentResult(status="failed", warnings=["Planning was cancelled."]), attempt - 1

            await self._emit(
                workflow_id,
                ev.TASK_STARTED,
                {
                    "task_id": task.task_id,
                    "agent": task.assigned_agent,
                    "attempt": attempt,
                    "description": task.description,
                },
            )
            await self.recorder.task_started(workflow_id, task, attempt)

            context = self._context(
                task, plan, user_request, user_id, results, workflow_id
            )
            try:
                result = await asyncio.wait_for(
                    runner(context), timeout=task.timeout_seconds
                )
            except (asyncio.TimeoutError, TimeoutError):
                last_error = f"timed out after {task.timeout_seconds}s"
                log.warning("task_timeout", task_id=task.task_id, attempt=attempt)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_error = "something unexpected went wrong"  # the details are logged, not stored
                log.warning(
                    "task_error", task_id=task.task_id, attempt=attempt, error=str(exc)
                )
            else:
                if result.status == "success":
                    return result, attempt
                last_error = "; ".join(result.warnings) or "no further detail"

            if attempt < attempts:
                await self._emit(
                    workflow_id,
                    ev.TASK_RETRYING,
                    {"task_id": task.task_id, "attempt": attempt, "error": last_error},
                )
                await self.recorder.task_retrying(workflow_id, task, attempt, last_error)
                delay = min(
                    _BACKOFF_CAP_SECONDS, _BACKOFF_BASE_SECONDS * (2 ** (attempt - 1))
                )
                await asyncio.sleep(delay * (0.5 + random.random() / 2))

        return (
            AgentResult(
                status="failed",
                warnings=[f"failed after {attempts} attempt(s): {last_error}"],
            ),
            attempts,
        )

    # --- the run ------------------------------------------------------------

    async def run(
        self, workflow_id: str, plan: Plan, user_request: str, user_id: str
    ) -> WorkflowOutcome:
        workflow_id = str(workflow_id)
        # Deliberately NOT clearing the cancel flag here. Planning runs before
        # this method, so a user who pressed Cancel while the page said
        # "waiting for the planner" had their request erased and the workflow
        # ran to completion anyway.
        if self._is_cancelled(workflow_id):
            return await self._finalise(
                workflow_id, user_id, "cancelled", {}, ["Planning was cancelled before it began."]
            )

        await self._emit(workflow_id, ev.WORKFLOW_STARTED, {"request": user_request})
        await self.recorder.plan_ready(workflow_id, user_id, plan, user_request)
        await self._emit(workflow_id, ev.PLAN_READY, {"plan": plan.model_dump()})

        results: dict[int, AgentResult] = {}
        attempts_used: dict[int, int] = {}
        resolved: set[int] = set()   # succeeded, or failed but optional
        blocked: set[int] = set()    # failed and critical
        optional_failures: set[int] = set()
        semaphore = asyncio.Semaphore(max(1, self.max_parallel))

        async def guarded(task: PlanTask) -> tuple[int, AgentResult, int]:
            async with semaphore:
                outcome, used = await self._run_task(
                    task, plan, user_request, user_id, results, workflow_id
                )
                return task.task_id, outcome, used

        while remaining_task_ids(plan, resolved, blocked):
            if self._is_cancelled(workflow_id):
                return await self._finalise(
                    workflow_id, user_id, "cancelled", results, ["Planning was cancelled."]
                )

            batch = ready_tasks(plan, resolved, blocked)
            if not batch:
                stuck = remaining_task_ids(plan, resolved, blocked)
                return await self._finalise(
                    workflow_id,
                    user_id,
                    "failed",
                    results,
                    [f"Planning stopped early: {_titles(stuck)} could not run."],
                )

            # return_exceptions keeps one task's unexpected error from
            # abandoning its siblings mid-flight and skipping finalisation,
            # which would leave the stream open forever exactly as a planning
            # failure used to.
            settled = await asyncio.gather(
                *[guarded(t) for t in batch], return_exceptions=True
            )
            completed: list[tuple[int, AgentResult]] = []
            for task, outcome in zip(batch, settled):
                if isinstance(outcome, BaseException):
                    log.warning(
                        "task_crashed", task_id=task.task_id, error=str(outcome)
                    )
                    completed.append(
                        (
                            task.task_id,
                            AgentResult(
                                status="failed",
                                warnings=["Something unexpected went wrong with this step."],
                            ),
                        )
                    )
                else:
                    task_id, result, used = outcome
                    attempts_used[task_id] = used
                    completed.append((task_id, result))

            for task_id, result in sorted(completed, key=lambda pair: pair[0]):
                results[task_id] = result
                task = next(t for t in plan.tasks if t.task_id == task_id)

                await self.recorder.task_finished(
                    workflow_id, user_id, task, result, attempts=attempts_used.get(task_id)
                )

                if result.status == "success":
                    resolved.add(task_id)
                    await self._emit(
                        workflow_id,
                        ev.TASK_COMPLETED,
                        {
                            "task_id": task_id,
                            "agent": task.assigned_agent,
                            "summary": result.summary[:500],
                            "warnings": result.warnings,
                        },
                    )
                elif task.criticality == "optional":
                    # Resolved, not successful: dependents may proceed and will
                    # be told what failed.
                    resolved.add(task_id)
                    optional_failures.add(task_id)
                    await self._emit(
                        workflow_id,
                        ev.TASK_FAILED,
                        {
                            "task_id": task_id,
                            "agent": task.assigned_agent,
                            "criticality": "optional",
                            "warnings": result.warnings,
                        },
                    )
                else:
                    blocked.add(task_id)
                    await self._emit(
                        workflow_id,
                        ev.TASK_FAILED,
                        {
                            "task_id": task_id,
                            "agent": task.assigned_agent,
                            "criticality": "critical",
                            "warnings": result.warnings,
                        },
                    )

            if blocked:
                return await self._finalise(
                    workflow_id,
                    user_id,
                    "failed",
                    results,
                    [f"The trip could not be planned: {_titles(blocked)} did not complete."],
                )

        status = (
            "completed_with_errors"
            if optional_failures
            else (
                "completed_with_warnings"
                if self._has_unverified(results)
                else "completed"
            )
        )
        extra = (
            [f"Some parts could not be completed: {_titles(optional_failures)}."]
            if optional_failures
            else []
        )
        return await self._finalise(workflow_id, user_id, status, results, extra)

    # --- finishing ----------------------------------------------------------

    @staticmethod
    def _has_unverified(results: dict[int, AgentResult]) -> bool:
        """True when anything reached the answer without evidence.

        Read structurally rather than by sniffing warning text: the response
        agent reports unverified claims as claims, and verification reports
        issues on its report object.
        """
        for result in results.values():
            if any(
                c.source_number is None and not c.calculation for c in result.claims
            ):
                return True
            report = result.data
            if report is not None and getattr(report, "issues", None):
                return True
        return False

    async def _finalise(
        self,
        workflow_id: str,
        user_id: str | None,
        status: str,
        results: dict[int, AgentResult],
        warnings: list[str],
    ) -> WorkflowOutcome:
        plan_warnings = list(warnings)
        for task_id in sorted(results):
            for warning in results[task_id].warnings:
                plan_warnings.append(f"{title_for_task(task_id)}: {warning}")

        # The response task's summary is the user-facing answer; fall back to
        # the last successful task so a partial run still says something.
        final_answer = ""
        for task_id in sorted(results, reverse=True):
            if results[task_id].summary and results[task_id].status == "success":
                final_answer = results[task_id].summary
                break

        await self.recorder.finish(
            workflow_id, user_id, state=status, warnings=plan_warnings[:200]
        )
        await self._emit(
            workflow_id,
            ev.WORKFLOW_FINISHED,
            {"status": status, "totals": {}, "warnings": plan_warnings[:50]},
        )
        self._release(workflow_id)

        return WorkflowOutcome(
            status=status,
            final_answer=final_answer,
            task_results=results,
            warnings=plan_warnings,
        )
