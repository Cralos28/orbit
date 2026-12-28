"""Work out sums safely: only numbers and basic operations, never Python code."""

import ast
import operator

MAX_LENGTH = 200
MAX_POWER = 100
MAX_DIGITS = 30

OPERATIONS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def calculate(expression):
    """Return the result as text, with a decimal comma, or raise ValueError."""
    if len(expression) > MAX_LENGTH:
        raise ValueError("the expression is too long")
    try:
        result = _value(ast.parse(expression.strip(), mode="eval").body)
        if isinstance(result, float) and result.is_integer():
            result = int(result)
        if isinstance(result, complex) or not abs(result) < 10**MAX_DIGITS:  # Also NaN.
            raise ValueError("the result is not a number that can be shown")
        # 12 digits hide rounding noise, such as 0.1 + 0.2 = 0.30000000000000004.
        text = str(result) if isinstance(result, int) else f"{result:.12g}"
    except ZeroDivisionError:
        raise ValueError("cannot divide by zero") from None
    except (SyntaxError, OverflowError, RecursionError, MemoryError):
        raise ValueError("use only numbers, + - * / % ** and brackets") from None
    return text.replace(".", ",")


def _value(node):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in OPERATIONS:
        return OPERATIONS[type(node.op)](_value(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATIONS:
        left, right = _value(node.left), _value(node.right)
        # Without limits, 9**9**9 would freeze the computer.
        if isinstance(node.op, ast.Pow) and (abs(right) > MAX_POWER or abs(left) > 10**MAX_DIGITS):
            raise ValueError("the power is too large")
        return OPERATIONS[type(node.op)](left, right)
    raise ValueError("use only numbers, + - * / % ** and brackets")
