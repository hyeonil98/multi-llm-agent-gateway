import inspect
import re

import calc
import pytest
from calc import evaluate


@pytest.mark.parametrize("expr, expected", [
    ("1+2", 3), ("2+3*4", 14), ("(2+3)*4", 20), ("8-3-2", 3), ("8/4/2", 1.0), ("2*3/4", 1.5),
    ("-3", -3), ("-(2+3)", -5), ("2*-3", -6), ("--3", 3), ("+-3", -3), ("-2*-2", 4),
    ("1.5+1.5", 3.0), (" 1 +\t2 ", 3), ("((1))", 1), ("10-(2-(3-4))", 7), ("0", 0), ("3-+2", 1),
])
def test_value(expr, expected):
    got = evaluate(expr)
    assert got == expected
    assert type(got) is type(expected)


def test_division_is_float():
    assert type(evaluate("4/2")) is float


def test_int_stays_int():
    assert type(evaluate("2*3-1")) is int


def test_zero_division():
    with pytest.raises(ZeroDivisionError):
        evaluate("1/(2-2)")


@pytest.mark.parametrize("bad", ["", "   ", "1 2", "(1+2", "1+2)", "()", "1+", "*1", "2(3)", "(2)3",
                                 "1..2", "1.", ".5", "2^3", "a+1", "1+*2", ")("])
def test_invalid(bad):
    with pytest.raises(ValueError):
        evaluate(bad)


def test_no_eval():
    src = inspect.getsource(calc)
    assert not re.search(r"(?<![\w.])(eval|exec|compile)\s*\(", src)
    assert not re.search(r"^\s*(import\s+ast|from\s+ast\s)", src, re.M)
