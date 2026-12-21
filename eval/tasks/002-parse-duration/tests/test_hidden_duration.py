import pytest
from duration import parse_duration


@pytest.mark.parametrize("text, expected", [
    ("1h30m", 5400), ("2d", 172800), ("45s", 45), ("1d2h3m4s", 93784),
    (" 1H ", 3600), ("0s", 0), ("90m", 5400),
])
def test_valid(text, expected):
    assert parse_duration(text) == expected


@pytest.mark.parametrize("text", ["", "   ", "10", "30m1h", "1h1h", "5x", "-1h", "1.5h", "h", "1h 30m x"])
def test_invalid(text):
    with pytest.raises(ValueError):
        parse_duration(text)
