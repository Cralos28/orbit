import pytest

from orbit.calculator import calculate


@pytest.mark.parametrize(
    "expression, expected",
    [
        ("2+3*4", "14"),
        ("(2+3)*4", "20"),
        ("0.1+0.2", "0,3"),
        ("94/4", "23,5"),
        ("10/5", "2"),
        ("30*7/100", "2,1"),
        ("-3 + 1", "-2"),
        ("2**10", "1024"),
        ("16**0.5", "4"),
        ("123456789*987654321", "121932631112635269"),
    ],
)
def test_calculate(expression, expected):
    assert calculate(expression) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "",
        "abc",
        "3,5*2",
        "1/0",
        "9**9**9",
        "(10**30)**100",
        "(-1)**0.5",
        "1e999-1e999",
        "__import__('os').getcwd()",
        "'a'*3",
        "True+1",
        "[1][0]",
        "1+" * 150 + "1",
        "(" * 150 + "1" + ")" * 40,
    ],
)
def test_refuses_anything_else(expression):
    with pytest.raises(ValueError):
        calculate(expression)
