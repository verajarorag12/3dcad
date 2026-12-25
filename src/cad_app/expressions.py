"""Safe AST-based arithmetic expression evaluator for parametric CAD dimensions."""

from __future__ import annotations

import ast
import math
from collections.abc import Mapping


class ExpressionError(ValueError):
    """Raised when a parameter or dimension expression is invalid."""


_ALLOWED_FUNCTIONS: dict[str, object] = {
    "abs": abs,
    "min": min,
    "max": max,
    "round": round,
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "atan2": math.atan2,
    "radians": math.radians,
    "degrees": math.degrees,
    "floor": math.floor,
    "ceil": math.ceil,
}

_ALLOWED_CONSTANTS: dict[str, float] = {
    "pi": math.pi,
    "tau": math.tau,
    "e": math.e,
}

_BINARY_OPS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
    ast.FloorDiv: lambda a, b: a // b,
    ast.Mod: lambda a, b: a % b,
    ast.Pow: lambda a, b: a**b,
}

_UNARY_OPS = {
    ast.UAdd: lambda a: +a,
    ast.USub: lambda a: -a,
}


def _eval_node(node: ast.AST, variables: Mapping[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, variables)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ExpressionError(f"Unsupported literal: {node.value!r}")
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in variables:
            return float(variables[node.id])
        if node.id in _ALLOWED_CONSTANTS:
            return _ALLOWED_CONSTANTS[node.id]
        raise ExpressionError(f"Unknown parameter '{node.id}'")
    if isinstance(node, ast.UnaryOp):
        op = _UNARY_OPS.get(type(node.op))
        if op is None:
            raise ExpressionError("Unsupported unary operator")
        return float(op(_eval_node(node.operand, variables)))
    if isinstance(node, ast.BinOp):
        op = _BINARY_OPS.get(type(node.op))
        if op is None:
            raise ExpressionError("Unsupported binary operator")
        left = _eval_node(node.left, variables)
        right = _eval_node(node.right, variables)
        try:
            result = float(op(left, right))
        except ZeroDivisionError as exc:
            raise ExpressionError("Division by zero") from exc
        if not math.isfinite(result):
            raise ExpressionError("Expression evaluated to a non-finite value")
        return result
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.keywords:
            raise ExpressionError("Unsupported function call")
        fn = _ALLOWED_FUNCTIONS.get(node.func.id)
        if fn is None:
            raise ExpressionError(f"Unsupported function '{node.func.id}'")
        args = [_eval_node(arg, variables) for arg in node.args]
        try:
            result = float(fn(*args))  # type: ignore[operator]
        except (TypeError, ValueError) as exc:
            raise ExpressionError(f"Invalid arguments to '{node.func.id}': {exc}") from exc
        if not math.isfinite(result):
            raise ExpressionError("Function call produced non-finite result")
        return result
    raise ExpressionError(f"Unsupported expression syntax: {type(node).__name__}")


def evaluate_expression(
    expr: str | int | float,
    variables: Mapping[str, float] | None = None,
) -> float:
    """Evaluate a numeric literal or parameter expression safely."""
    if isinstance(expr, bool):
        raise ExpressionError("Boolean values are not valid dimensions")
    if isinstance(expr, (int, float)):
        value = float(expr)
        if not math.isfinite(value):
            raise ExpressionError("Non-finite numeric value")
        return value
    text = expr.strip()
    if not text:
        raise ExpressionError("Expression cannot be empty")
    try:
        parsed = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ExpressionError(f"Invalid expression '{expr}': {exc.msg}") from exc
    return _eval_node(parsed, variables or {})


def resolve_parameter_table(
    definitions: list[tuple[str, str | int | float]],
) -> tuple[dict[str, float], dict[str, str]]:
    """Resolve named parameters in dependency order, returning values and per-param errors."""
    remaining = list(definitions)
    resolved: dict[str, float] = {}
    errors: dict[str, str] = {}

    for _ in range(len(remaining) + 1):
        if not remaining:
            break
        progressed = False
        next_remaining: list[tuple[str, str | int | float]] = []
        for name, expr in remaining:
            if not name.isidentifier():
                errors[name] = f"Invalid parameter name '{name}'"
                progressed = True
                continue
            if name in _ALLOWED_CONSTANTS or name in _ALLOWED_FUNCTIONS:
                errors[name] = f"'{name}' is a reserved math identifier"
                progressed = True
                continue
            try:
                resolved[name] = evaluate_expression(expr, resolved)
                progressed = True
            except ExpressionError as exc:
                next_remaining.append((name, expr))
                errors[name] = str(exc)
        if not progressed:
            break
        for name, _ in next_remaining:
            errors.pop(name, None)
        remaining = next_remaining

    for name, expr in remaining:
        try:
            evaluate_expression(expr, resolved)
        except ExpressionError as exc:
            errors[name] = str(exc)

    return resolved, errors
