"""Agent results must be storable.

A real seed run failed with "cannot encode object: VerificationReport" because
`AgentResult.to_dict()` passed `data` straight through. Nothing caught it: the
fakes only ever produced `data=None` or a plain dict, so no test persisted a
dataclass. These tests assert the contract directly — the dict must contain
only BSON-encodable primitives, whatever an agent put in `data`.
"""

from dataclasses import dataclass

import pytest
from bson import BSON

from agentflow.agents.base import AgentResult, Claim, SourceRef, to_storable
from agentflow.agents.verification import VerificationReport


def _assert_encodable(document: dict) -> None:
    # The real check: the driver must accept it.
    BSON.encode({"result": document})


def test_verification_report_is_encodable():
    result = AgentResult(
        status="success",
        summary="checked",
        data=VerificationReport(
            checks={"sources_valid": True},
            issues=["a problem"],
            unverified_claims=[Claim(text="unsupported", source_number=None)],
            review="a review",
        ),
    )
    document = result.to_dict()
    _assert_encodable(document)
    assert document["data"]["checks"]["sources_valid"] is True
    assert document["data"]["issues"] == ["a problem"]
    assert document["data"]["unverified_claims"][0]["text"] == "unsupported"


def test_full_result_with_claims_and_sources_is_encodable():
    result = AgentResult(
        status="success",
        summary="a summary",
        claims=[
            Claim(text="cited", source_number=1, verified=True),
            Claim(text="computed", calculation="2+2=4", verified=True),
        ],
        sources=[SourceRef(1, "A title", "https://a.test")],
        warnings=["a warning"],
        data={"execution_status": "executed"},
    )
    _assert_encodable(result.to_dict())


def test_none_data_is_preserved():
    assert AgentResult(status="success").to_dict()["data"] is None


@dataclass
class _Opaque:
    value: int


def test_an_unknown_object_degrades_to_a_string():
    # Better a readable string in the record than a failed write.
    document = AgentResult(status="success", data=_Opaque(7)).to_dict()
    _assert_encodable(document)
    assert isinstance(document["data"], str)


@pytest.mark.parametrize(
    "value,expected",
    [
        (None, None),
        ("text", "text"),
        (5, 5),
        (1.5, 1.5),
        (True, True),
        ({"a": [1, 2]}, {"a": [1, 2]}),
        ((1, 2), [1, 2]),
    ],
)
def test_to_storable_passes_plain_values_through(value, expected):
    assert to_storable(value) == expected


def test_nested_dataclasses_are_converted():
    nested = {"report": VerificationReport(checks={"ok": True})}
    out = to_storable(nested)
    _assert_encodable({"wrapped": out})
    assert out["report"]["checks"]["ok"] is True
