import itertools

import pytest
from semver import compare

ORDER = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta", "1.0.0-beta.2",
         "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0", "1.0.1", "1.1.0", "1.10.0", "2.0.0"]


@pytest.mark.parametrize("a, b", list(itertools.combinations(ORDER, 2)))
def test_order(a, b):
    assert compare(a, b) == -1
    assert compare(b, a) == 1


@pytest.mark.parametrize("a, b", [("1.0.0", "1.0.0"), ("1.0.0+build.1", "1.0.0+other"),
                                  ("1.0.0-rc.1+x", "1.0.0-rc.1"), ("0.0.0", "0.0.0")])
def test_equal(a, b):
    assert compare(a, b) == 0


def test_numeric_not_string():
    assert compare("1.0.0-2", "1.0.0-10") == -1
    assert compare("1.0.0-1", "1.0.0-a") == -1
    assert compare("1.0.0-A", "1.0.0-a") == -1  # ASCII


def test_hyphen_identifier():
    assert compare("1.0.0-x-y", "1.0.0-x-z") == -1
    assert compare("1.0.0+001", "1.0.0") == 0  # BUILD 는 앞 0 허용


@pytest.mark.parametrize("bad", ["", "v1.0.0", "1.0", "1.0.0.0", "01.0.0", "1.00.0", "1.0.0-01",
                                 "1.0.0-", "1.0.0+", "1.0.0-a..b", " 1.0.0", "1.0.0-a_b", "1.-1.0"])
def test_invalid(bad):
    with pytest.raises(ValueError):
        compare(bad, "1.0.0")
