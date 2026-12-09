"""Deterministic arithmetic over an AST allowlist.

Ported from v2, where it was already sound: it walks the parsed tree and
accepts only numeric literals, a fixed set of operators, and named maths
functions. There is no `eval` anywhere near it, so `__import__('os')` is not
"blocked" by a denylist: it simply has no node type that the evaluator
recognises.

Every figure in a trip's budget is computed here (`agentflow.travel.money`) and
re-evaluated by the verification agent, so no arithmetic is ever left to a
language model. A model that is 99% accurate at multiplication is a liability in
a budget breakdown.
"""

import ast
import math
import operator
from typing import Any

_MAX_EXPRESSION_LENGTH = 200
_MAX_EXPONENT = 10

#: Results must stay inside a signed 64-bit integer. MongoDB cannot encode a
#: larger int, so a bigger result would escape as an OverflowError when it was
#: stored, outside any handler, and kill the task with an opaque message.
_MAX_MAGNITUDE = 2**62

#: Only the innermost exponent was checked, so nesting multiplied it: six
#: levels of `(…**10)**10` is 35 characters and already past Python's digit
#: limit, and a few more allocates gigabytes. The calculator runs synchronously
#: on the event loop, so that freezes the whole server. Estimating the size
#: before computing is what keeps a plain-language "multiply these huge
#: numbers" request from being a denial of service.
_MAX_RESULT_DIGITS = 19

_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}

_FUNCTIONS: dict[str, Any] = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
    "abs": abs,
    "round": round,
    "ceil": math.ceil,
    "floor": math.floor,
    "min": min,
    "max": max,
}


def _guard_magnitude(value: Any) -> None:
    """Refuse a result too large to store or to be meant seriously."""
    if isinstance(value, int) and abs(value) > _MAX_MAGNITUDE:
        raise ValueError(
            "result is too large; this calculator works to 64-bit integers"
        )


def _guard_power(base: Any, exponent: Any) -> None:
    """Estimate the size of a power *before* computing it.

    Computing first and checking after is no protection: the allocation is the
    attack.
    """
    if base in (0, 1, -1) or exponent <= 0:
        return
    digits = math.log10(abs(base)) * float(exponent) if base else 0
    if digits > _MAX_RESULT_DIGITS:
        raise ValueError(
            "result is too large; this calculator works to 64-bit integers"
        )


def _evaluate(node: ast.AST) -> Any:
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)

    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("only numeric literals are allowed")
        return node.value

    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Pow):
            if abs(right) > _MAX_EXPONENT:
                raise ValueError("exponent is too large")
            _guard_power(left, right)
        result = _BINARY[type(node.op)](left, right)
        _guard_magnitude(result)
        return result

    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_evaluate(node.operand))

    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCTIONS
        and not node.keywords
    ):
        return _FUNCTIONS[node.func.id](*[_evaluate(arg) for arg in node.args])

    raise ValueError("only numeric arithmetic and approved maths functions are allowed")


def calculate(expression: str) -> dict:
    """Evaluate an arithmetic expression.

    Returns a result dict rather than raising, because this is a tool result
    the agent must be able to read and report on.
    """
    try:
        if not isinstance(expression, str):
            raise ValueError("expression must be a string")
        if len(expression) > _MAX_EXPRESSION_LENGTH:
            raise ValueError(
                f"expression must be under {_MAX_EXPRESSION_LENGTH} characters"
            )
        result = _evaluate(ast.parse(expression, mode="eval"))
        if isinstance(result, float) and not math.isfinite(result):
            raise ValueError("result is not a finite number")
        return {"status": "success", "expression": expression, "result": result}
    except Exception as exc:
        return {"status": "failed", "expression": str(expression), "error": str(exc)}
