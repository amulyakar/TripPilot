"""The model router: three models behind one call, with measured headroom.

This is the component that turns the hardest constraint into a feature. Groq
allows 8,000 tokens per minute *per model*, and the three text models have
independent buckets (verified 2026-11-12), so the real ceiling is ~24,000 TPM
if you route around whichever model is depleted. A single-model client would
spend a multi-agent workflow sitting in backoff.

Three guards run before each attempt, cheapest first:
  1. an open circuit breaker skips a model known to be failing;
  2. a depleted bucket skips a model that cannot afford the call — measured
     from `x-ratelimit-remaining-*`, not estimated;
  3. only then is the request sent.

There is deliberately no retry pass after the chain is exhausted: the task
executor already retries with backoff, and two nested retry layers multiply
worst-case latency against the 90-second target.

Nothing about a call is written to the database: no model name, no token count, no
latency. Buckets and breakers live in memory, which is all they need. A call is logged
at debug level (which model answered, whether it was a fallback), and that is all.
"""

import json
import time
from dataclasses import dataclass
from typing import Any, Callable

from agentflow.errors import AllModelsUnavailableError
from agentflow.llm.breaker import CircuitBreaker
from agentflow.llm.buckets import BucketRegistry
from agentflow.llm.models import MODELS, ModelTier, chain_for
from agentflow.llm.tokens import count_tokens
from agentflow.llm.transport import RateLimited, TransportError
from agentflow.logging import get_logger

log = get_logger("agentflow.router")


@dataclass(frozen=True)
class ChatResult:
    text: str
    model: str
    usage: dict
    fallback_reason: str | None


def _messages_text(messages: list[dict]) -> str:
    return "\n".join(str(m.get("content", "")) for m in messages)


def _first_message(body: dict) -> dict:
    choices = body.get("choices") or []
    if not choices:
        raise ValueError("response contained no choices")
    return choices[0].get("message") or {}


def _content_of(body: dict) -> str:
    return str(_first_message(body).get("content") or "")


class ModelRouter:
    """Routes a call across a tier's model chain, skipping a model that is failing or spent.

    `db` is accepted so existing call sites (`ModelRouter(get_db())`) keep working, and is
    ignored: the router stores nothing.
    """

    def __init__(self, db: Any = None, transport: Any = None) -> None:
        if transport is None:
            from agentflow.llm.transport import GroqTransport

            transport = GroqTransport()
        self.transport = transport
        self.buckets = BucketRegistry()
        self.breakers: dict[str, CircuitBreaker] = {
            spec.id: CircuitBreaker() for spec in MODELS
        }

    # --- public API ---------------------------------------------------------

    async def chat(
        self,
        messages: list[dict],
        *,
        tier: ModelTier,
        max_tokens: int,
        reasoning_effort: str = "medium",
        purpose: str | None = None,
    ) -> ChatResult:
        parsed, model, usage, reason = await self._run_chain(
            messages,
            tier=tier,
            max_tokens=max_tokens,
            reasoning_effort=reasoning_effort,
            purpose=purpose,
            extra={},
            parse=_content_of,
        )
        return ChatResult(text=parsed, model=model, usage=usage, fallback_reason=reason)

    async def chat_structured(
        self,
        messages: list[dict],
        *,
        schema: dict,
        tier: ModelTier,
        max_tokens: int,
        reasoning_effort: str = "medium",
        purpose: str | None = None,
        schema_name: str = "result",
    ) -> dict:
        """Strict structured output. Verified to return valid JSON first time,
        which is why no regex extraction exists anywhere in this codebase."""
        extra = {
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                },
            }
        }
        parsed, _model, _usage, _reason = await self._run_chain(
            messages,
            tier=tier,
            max_tokens=max_tokens,
            reasoning_effort=reasoning_effort,
            purpose=purpose,
            extra=extra,
            parse=lambda body: json.loads(_content_of(body)),
        )
        if not isinstance(parsed, dict):
            raise AllModelsUnavailableError(
                "structured output was not a JSON object"
            )
        return parsed

    def health(self) -> dict[str, dict]:
        """Per-model health, for the agents screen."""
        return {
            spec.id: {
                "healthy": not self.breakers[spec.id].is_open,
                "failures": self.breakers[spec.id].failures,
                **self.buckets.get(spec.id).snapshot(),
            }
            for spec in MODELS
        }

    # --- the chain ----------------------------------------------------------

    async def _run_chain(
        self,
        messages: list[dict],
        *,
        tier: ModelTier,
        max_tokens: int,
        reasoning_effort: str,
        purpose: str | None,
        extra: dict,
        parse: Callable[[dict], Any],
    ) -> tuple[Any, str, dict, str | None]:
        prompt_tokens = count_tokens(_messages_text(messages))
        fallback_reason: str | None = None
        last_error: Exception | None = None

        for spec in chain_for(tier):
            breaker = self.breakers.setdefault(spec.id, CircuitBreaker())
            if breaker.is_open:
                fallback_reason = fallback_reason or "circuit_open"
                continue

            budgeted = min(max_tokens, spec.max_output)
            bucket = self.buckets.get(spec.id)
            if not bucket.can_afford(prompt_tokens + budgeted):
                fallback_reason = fallback_reason or "budget_exhausted"
                continue

            body: dict[str, Any] = {
                "messages": messages,
                "max_completion_tokens": budgeted,
                **extra,
            }
            # The prompt-guard classifiers are not reasoning models.
            if tier is not ModelTier.GUARD:
                body["reasoning_effort"] = reasoning_effort

            bucket.reserve(prompt_tokens + budgeted)
            started = time.perf_counter()
            try:
                response = await self.transport.create(spec.id, body)
            except RateLimited as exc:
                breaker.record_failure()
                fallback_reason, last_error = "rate_limited", exc
                continue
            except TransportError as exc:
                breaker.record_failure()
                fallback_reason, last_error = "error", exc
                continue

            latency_ms = int((time.perf_counter() - started) * 1000)
            bucket.update_from_headers(response.headers)

            try:
                parsed = parse(response.body)
            except Exception as exc:
                # Strict mode should make this unreachable; treat a malformed
                # body as that model failing rather than as a crash.
                breaker.record_failure()
                fallback_reason, last_error = "malformed_response", exc
                continue

            breaker.record_success()
            usage = response.body.get("usage") or {}
            log.debug(
                "model_call",
                purpose=purpose,
                model=spec.id,
                latency_ms=latency_ms,
                fallback_reason=fallback_reason,
            )
            return parsed, spec.id, usage, fallback_reason

        raise AllModelsUnavailableError(
            f"every model in the {tier.value} chain failed "
            f"(last reason: {fallback_reason}): {last_error}"
        )
