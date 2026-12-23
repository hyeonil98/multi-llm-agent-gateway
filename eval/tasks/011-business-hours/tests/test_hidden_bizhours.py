from datetime import date, timezone
from datetime import datetime as dt

import pytest
from bizhours import add_business_seconds, business_seconds

H = 3600
XMAS = frozenset({date(2026, 12, 25)})


@pytest.mark.parametrize("a,b,want", [
    (dt(2026, 12, 21, 9), dt(2026, 12, 21, 18), 8 * H),          # 월 하루
    (dt(2026, 12, 21, 0), dt(2026, 12, 22, 0), 8 * H),
    (dt(2026, 12, 21, 11, 30), dt(2026, 12, 21, 13, 30), H),     # 점심 제외
    (dt(2026, 12, 21, 12, 10), dt(2026, 12, 21, 12, 50), 0),
    (dt(2026, 12, 21, 17, 59, 59), dt(2026, 12, 21, 18, 0, 1), 1),
    (dt(2026, 12, 18, 17), dt(2026, 12, 21, 10), 2 * H),         # 금 → 월
    (dt(2026, 12, 19, 10), dt(2026, 12, 20, 15), 0),             # 주말
    (dt(2026, 12, 21, 9), dt(2026, 12, 28, 9), 40 * H),          # 한 주
    (dt(2026, 12, 21, 10), dt(2026, 12, 21, 10), 0),
    (dt(2026, 12, 21, 18), dt(2026, 12, 22, 9), 0),
])
def test_business_seconds(a, b, want):
    assert business_seconds(a, b) == want


def test_reverse_is_negative():
    assert business_seconds(dt(2026, 12, 21, 18), dt(2026, 12, 21, 9)) == -8 * H
    assert business_seconds(dt(2026, 12, 21, 10), dt(2026, 12, 18, 17)) == -2 * H


def test_holidays():
    assert business_seconds(dt(2026, 12, 24, 9), dt(2026, 12, 28, 9), XMAS) == 8 * H
    assert business_seconds(dt(2026, 12, 24, 9), dt(2026, 12, 28, 9)) == 16 * H
    assert business_seconds(dt(2026, 12, 25, 10), dt(2026, 12, 25, 11), {date(2026, 12, 25)}) == 0


def test_long_span():
    # 2026 년 평일 261 일
    assert business_seconds(dt(2026, 1, 1), dt(2027, 1, 1)) == 261 * 8 * H


@pytest.mark.parametrize("start,secs,want", [
    (dt(2026, 12, 21, 9), 1, dt(2026, 12, 21, 9, 0, 1)),
    (dt(2026, 12, 21, 11), H, dt(2026, 12, 21, 12)),              # 구간 끝에서 멈춤
    (dt(2026, 12, 21, 11), H + 1, dt(2026, 12, 21, 13, 0, 1)),
    (dt(2026, 12, 21, 12, 30), 60, dt(2026, 12, 21, 13, 1)),
    (dt(2026, 12, 21, 17), H, dt(2026, 12, 21, 18)),
    (dt(2026, 12, 21, 17), H + 60, dt(2026, 12, 22, 9, 1)),
    (dt(2026, 12, 18, 17, 30), H, dt(2026, 12, 21, 9, 30)),       # 금 → 월
    (dt(2026, 12, 19, 8), 60, dt(2026, 12, 21, 9, 1)),            # 토요일 시작
    (dt(2026, 12, 21, 7), 8 * H, dt(2026, 12, 21, 18)),
    (dt(2026, 12, 21, 9), 40 * H, dt(2026, 12, 25, 18)),
])
def test_add(start, secs, want):
    assert add_business_seconds(start, secs) == want


def test_add_zero_returns_start_even_outside_hours():
    assert add_business_seconds(dt(2026, 12, 19, 3, 4, 5), 0) == dt(2026, 12, 19, 3, 4, 5)
    assert add_business_seconds(dt(2026, 12, 21, 12, 30), 0) == dt(2026, 12, 21, 12, 30)


def test_add_with_holidays():
    assert add_business_seconds(dt(2026, 12, 24, 17), 2 * H, XMAS) == dt(2026, 12, 28, 10)
    assert add_business_seconds(dt(2026, 12, 24, 17), 2 * H) == dt(2026, 12, 25, 10)


def test_add_inverse_of_business_seconds():
    start = dt(2026, 12, 23, 10, 17, 3)
    for secs in (1, 599, 6 * H, 6 * H + 1, 13 * H, 50 * H + 7):
        t = add_business_seconds(start, secs, XMAS)
        assert business_seconds(start, t, XMAS) == secs


def test_validation():
    aware = dt(2026, 12, 21, 9, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        business_seconds(aware, dt(2026, 12, 21, 10))
    with pytest.raises(ValueError):
        business_seconds(dt(2026, 12, 21, 9), aware)
    with pytest.raises(ValueError):
        add_business_seconds(aware, 1)
    with pytest.raises(ValueError):
        business_seconds(dt(2026, 12, 21, 9, 0, 0, 5), dt(2026, 12, 21, 10))
    with pytest.raises(ValueError):
        add_business_seconds(dt(2026, 12, 21, 9), -1)
    for bad in (1.0, True, "1"):
        with pytest.raises(TypeError):
            add_business_seconds(dt(2026, 12, 21, 9), bad)
