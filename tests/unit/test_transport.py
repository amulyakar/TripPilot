"""Pins how the Groq raw response body is read.

The live contract check caught `raw.text` being an async method rather than a
string: `json.loads` received a bound method and every real call failed while
403 fixture-backed tests stayed green. These tests cover each shape the SDK
might present, so a future accessor change fails here rather than only in
production.
"""

import json

import pytest

from agentflow.llm.transport import body_of

PAYLOAD = {"model": "openai/gpt-oss-20b", "choices": []}


class _HttpResponse:
    def __init__(self, text: str) -> None:
        self.text = text


class RawWithHttpResponse:
    """What the SDK actually returns: text is an async method, and the
    underlying httpx response holds a plain string."""

    def __init__(self) -> None:
        self.http_response = _HttpResponse(json.dumps(PAYLOAD))

    async def text(self) -> str:
        return json.dumps(PAYLOAD)


class RawWithAsyncTextOnly:
    async def text(self) -> str:
        return json.dumps(PAYLOAD)


class RawWithSyncTextMethod:
    def text(self) -> str:
        return json.dumps(PAYLOAD)


class RawWithStringText:
    text = json.dumps(PAYLOAD)


class _Parsed:
    def model_dump(self) -> dict:
        return PAYLOAD


class RawWithParseOnly:
    def parse(self) -> _Parsed:
        return _Parsed()


@pytest.mark.parametrize(
    "raw",
    [
        RawWithHttpResponse(),
        RawWithAsyncTextOnly(),
        RawWithSyncTextMethod(),
        RawWithStringText(),
        RawWithParseOnly(),
    ],
)
async def test_body_is_extracted_from_every_shape(raw):
    assert await body_of(raw) == PAYLOAD


async def test_a_bound_method_is_never_passed_to_json_loads():
    # The actual bug: reading `.text` as an attribute gave a method object.
    raw = RawWithAsyncTextOnly()
    assert callable(raw.text)
    assert await body_of(raw) == PAYLOAD
