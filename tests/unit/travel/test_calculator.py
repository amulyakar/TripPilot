"""The calculator: every figure in a trip's budget goes through it, and verification
re-evaluates it. It must do exact arithmetic and refuse anything else."""

import pytest

from agentflow.travel.calculator import calculate


@pytest.mark.parametrize(
    "expression,expected",
    [
        ("(25/100)*800", 200),
        ("2+2", 4),
        ("10000 + 5000", 15000),
        ("sqrt(16)", 4.0),
        ("round(3.14159, 2)", 3.14),
        ("-5 + 3", -2),
        ("2**10", 1024),
    ],
)
def test_calculator_evaluates_arithmetic(expression, expected):
    result = calculate(expression)
    assert result["status"] == "success"
    assert result["result"] == expected


@pytest.mark.parametrize(
    "evil",
    [
        "__import__('os').system('whoami')",
        "open('/etc/passwd').read()",
        "2**99999999",
        "eval('1+1')",
        "().__class__.__bases__",
        "exec('x=1')",
        "[x for x in range(10)]",
        "lambda: 1",
        "1/0",
        "a + b",
    ],
)
def test_calculator_refuses_non_arithmetic(evil):
    assert calculate(evil)["status"] == "failed"


@pytest.mark.parametrize(
    "expression",
    [
        "10**10 * 10**10",          # exceeds int64: MongoDB cannot encode it
        "999999999 * 999999999 * 999999999",
        "(((((2**10)**10)**10)**10)**10)**10",  # nested powers: the DoS shape
        "((((9**9)**9)**9)**9)**9",
    ],
)
def test_calculator_refuses_results_it_cannot_store(expression):
    # A result past int64 used to escape as an OverflowError when it was stored,
    # outside the handler's try block, killing the task with an opaque message.
    # The nested forms never finished computing.
    result = calculate(expression)
    assert result["status"] == "failed"
    assert "too large" in result["error"]


def test_a_nested_power_is_refused_quickly():
    # Proof it is rejected before allocation, not after: computing this would
    # take far longer and freeze the event loop with it.
    import time

    started = time.perf_counter()
    assert calculate("(((((9**9)**9)**9)**9)**9)**9")["status"] == "failed"
    assert time.perf_counter() - started < 0.5


def test_realistic_large_arithmetic_still_works():
    # The bound must not break ordinary money maths.
    assert calculate("2500000 * 12")["result"] == 30_000_000
    assert calculate("(18/100) * 2450000")["result"] == pytest.approx(441000.0)


def test_calculator_rejects_an_overlong_expression():
    assert calculate("1+" * 200 + "1")["status"] == "failed"


def test_calculator_rejects_a_non_string():
    assert calculate(None)["status"] == "failed"  # type: ignore[arg-type]
