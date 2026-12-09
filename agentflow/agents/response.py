"""The response agent: assemble the final answer, and be honest in it.

The answer for a trip is deterministic Markdown composed from the structured results of the
tasks before it, with no model (`agentflow.agents.travel_response`): Summary, Flights, Hotel,
Budget, Day-by-day plan, Weather, Bookings, then a Sources list with real URLs, an explicit
"Unverified claims" section when anything could not be traced to a source or a calculation,
and "Not established" for what the plan could not find.

That unverified section is the whole point. The alternative is silence about the gap, which is
what this system was rewritten to stop doing. A reader who sees "unverified" can go and check;
a reader who sees confident prose cannot.
"""

from agentflow.agents.base import AgentContext, AgentResult
from agentflow.agents.travel_response import run_travel_response


async def run_response(ctx: AgentContext) -> AgentResult:
    return await run_travel_response(ctx)
