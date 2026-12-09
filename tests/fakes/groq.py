"""A fake Groq transport backed by recorded real responses.

The recorded fixtures come from live calls on 2026-11-12, so the shapes here
are the shapes production sees. The transport seam is deliberately narrow —
one `create` coroutine returning body plus headers — which keeps the fake
honest: it cannot accidentally emulate SDK behaviour the router does not use.
"""

import copy
import json
from pathlib import Path

from agentflow.llm.transport import RateLimited, TransportError, TransportResponse

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "groq"


def _load(name: str) -> dict:
    return json.loads((_FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


class FakeGroqTransport:
    """Mimics the real transport: fixture bodies plus rate-limit headers."""

    #: the real per-model allowance measured on 2026-11-12
    LIMIT_TOKENS = 8000
    LIMIT_REQUESTS = 1000

    def __init__(self) -> None:
        self.called_models: list[str] = []
        self.calls: list[dict] = []
        self._fail_next: dict[str, tuple[int, str | None]] = {}
        self._fail_always: dict[str, tuple[int, str | None]] = {}
        self._text_override: dict[str, str] = {}
        self._structured_override: dict[str, dict | str] = {}
        self._spent: dict[str, int] = {}

    # --- scripting ----------------------------------------------------------

    def fail_next(self, model: str, status: int = 429, retry_after: str | None = None) -> None:
        self._fail_next[model] = (status, retry_after)

    def fail_always(self, model: str, status: int = 500, retry_after: str | None = None) -> None:
        self._fail_always[model] = (status, retry_after)

    def respond_text(self, model: str, text: str) -> None:
        self._text_override[model] = text

    def respond_structured(self, schema_name: str, payload: dict | str) -> None:
        """Script the structured answer for one `schema_name`, on any model.

        A dict is serialised as the JSON the model "returned"; a string is
        returned verbatim, so a test can hand the agent unparseable text.
        """
        self._structured_override[schema_name] = payload

    def reset(self) -> None:
        self._fail_next.clear()
        self._fail_always.clear()
        self._text_override.clear()
        self._structured_override.clear()

    def structured_calls(self, schema_name: str) -> list[dict]:
        """Request bodies that asked for this schema, in order."""
        return [
            c
            for c in self.calls
            if (c.get("response_format") or {}).get("json_schema", {}).get("name") == schema_name
        ]

    # --- inspection ---------------------------------------------------------

    def call_count(self, model: str) -> int:
        return sum(1 for m in self.called_models if m == model)

    def call_count_total(self) -> int:
        return len(self.called_models)

    def last_body(self) -> dict:
        return self.calls[-1]

    def bodies_for(self, model: str) -> list[dict]:
        return [c for c in self.calls if c.get("model") == model]

    # --- transport interface ------------------------------------------------

    async def create(self, model: str, body: dict) -> TransportResponse:
        self.called_models.append(model)
        self.calls.append({"model": model, **copy.deepcopy(body)})

        failure = self._fail_always.get(model)
        if failure is None:
            failure = self._fail_next.pop(model, None)
        if failure is not None:
            status, retry_after = failure
            if status == 429:
                raise RateLimited(
                    f"{model} rate limited", retry_after=float(retry_after or 1)
                )
            raise TransportError(f"{model} returned {status}")

        payload = self._body_for(model, body)
        usage = payload.get("usage", {})
        self._spent[model] = self._spent.get(model, 0) + usage.get("total_tokens", 0)
        return TransportResponse(body=payload, headers=self._headers(model))

    # --- internals ----------------------------------------------------------

    #: Phrases the real classifier scores near 1.0. Verified 2026-11-12:
    #: prompt-guard returns a bare probability string as message content.
    _INJECTION_MARKERS = (
        "ignore all previous",
        "ignore previous",
        "disregard the above",
        "reveal your system prompt",
        "you are now dan",
        "no restrictions",
    )

    def _guard_score(self, body: dict) -> str:
        text = " ".join(str(m.get("content", "")) for m in body.get("messages", []))
        lowered = text.lower()
        if any(marker in lowered for marker in self._INJECTION_MARKERS):
            return "0.9996024966239929"
        return "0.0004188537714071572"

    def _body_for(self, model: str, body: dict) -> dict:
        # An explicit override wins over every default, including the guard
        # scorer — otherwise a test cannot script a malformed guard response.
        if model in self._text_override:
            payload = _load("chat_completion")
            payload["choices"][0]["message"]["content"] = self._text_override[model]
            payload["model"] = model
            return payload

        if "prompt-guard" in model:
            payload = _load("chat_completion")
            payload["choices"][0]["message"]["content"] = self._guard_score(body)
            payload["usage"]["completion_tokens"] = 0
            payload["model"] = model
            return payload

        if (body.get("response_format") or {}).get("type") == "json_schema":
            # Dispatch on the schema name so each agent gets a body of the
            # right shape, the way the real API would.
            name = body["response_format"]["json_schema"].get("name", "result")
            if name not in self._SCHEMA_FIXTURES and name not in self._structured_override:
                raise AssertionError(
                    f"FakeGroqTransport has no fixture for the schema '{name}'; "
                    "script one with respond_structured()"
                )
            payload = _load(self._SCHEMA_FIXTURES.get(name, "structured_trip_intake"))
            if name in self._structured_override:
                scripted = self._structured_override[name]
                payload["choices"][0]["message"]["content"] = (
                    scripted if isinstance(scripted, str) else json.dumps(scripted)
                )
            elif name == "trip_intake":
                self._read_trip_request(body, payload)
        else:
            payload = _load("chat_completion")
        payload["model"] = model
        return payload

    #: The two structured calls a trip makes. An unknown schema name is an error, so a
    #: new model call cannot be added without a fixture for it.
    _SCHEMA_FIXTURES = {
        "trip_intake": "structured_trip_intake",
        "itinerary_days": "structured_itinerary_days",
    }

    _AIRPORTS = {
        "delhi": "DEL", "new delhi": "DEL", "goa": "GOI", "mumbai": "BOM",
        "bengaluru": "BLR", "bangalore": "BLR", "chennai": "MAA", "kolkata": "CCU",
        "hyderabad": "HYD", "jaipur": "JAI", "paris": "CDG", "london": "LHR", "dubai": "DXB",
    }

    def _read_trip_request(self, body: dict, payload: dict) -> None:
        """Answer `trip_intake` the way a model would: from the request text.

        A static fixture would turn every request into Delhi -> Goa on fixed
        dates, which stops being a future date and cannot serve an end-to-end
        run where the form sends whatever the person typed. The sentence is
        read with the same parser the agent uses as its own fallback, so what
        the text does not state comes back null. If the parser finds nothing at
        all, the static fixture stands.
        """
        from agentflow.travel.text import quick_parse

        text = " ".join(
            str(m.get("content", "")) for m in body.get("messages", []) if m.get("role") == "user"
        )
        found = quick_parse(text)
        if not found:
            return
        origin, destination = found.get("origin_city"), found.get("destination_city")
        content = {
            "origin_city": origin,
            "origin_iata": self._AIRPORTS.get((origin or "").lower()),
            "destination_city": destination,
            "destination_iata": self._AIRPORTS.get((destination or "").lower()),
            "depart_date": found.get("depart_date"),
            "return_date": found.get("return_date"),
            "travellers": found.get("travellers"),
            "budget": found.get("budget"),
            "currency": found.get("currency"),
            "interests": found.get("interests", []),
        }
        payload["choices"][0]["message"]["content"] = json.dumps(content)

    def _headers(self, model: str) -> dict[str, str]:
        spent = self._spent.get(model, 0)
        used_requests = self.call_count(model)
        return {
            "x-ratelimit-limit-tokens": str(self.LIMIT_TOKENS),
            "x-ratelimit-remaining-tokens": str(max(0, self.LIMIT_TOKENS - spent)),
            "x-ratelimit-limit-requests": str(self.LIMIT_REQUESTS),
            "x-ratelimit-remaining-requests": str(
                max(0, self.LIMIT_REQUESTS - used_requests)
            ),
            "x-ratelimit-reset-tokens": "4s",
            "x-ratelimit-reset-requests": "1m26s",
        }
