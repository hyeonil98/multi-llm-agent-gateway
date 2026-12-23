from datetime import datetime as dt
from datetime import timezone

import pytest
from cron import next_run


@pytest.mark.parametrize("expr,after,want", [
    ("* * * * *", dt(2026, 1, 1, 10, 0, 0), dt(2026, 1, 1, 10, 1)),
    ("* * * * *", dt(2026, 1, 1, 10, 0, 30), dt(2026, 1, 1, 10, 1)),
    ("* * * * *", dt(2026, 12, 31, 23, 59, 59, 999), dt(2027, 1, 1, 0, 0)),
    ("30 * * * *", dt(2026, 1, 1, 10, 30), dt(2026, 1, 1, 11, 30)),
    ("30 * * * *", dt(2026, 1, 1, 10, 29, 59), dt(2026, 1, 1, 10, 30)),
    ("*/15 * * * *", dt(2026, 1, 1, 10, 46), dt(2026, 1, 1, 11, 0)),
    ("5/20 * * * *", dt(2026, 1, 1, 10, 26), dt(2026, 1, 1, 10, 45)),
    ("10-50/20 * * * *", dt(2026, 1, 1, 10, 51), dt(2026, 1, 1, 11, 10)),
    ("0 9,17 * * *", dt(2026, 1, 1, 9, 0), dt(2026, 1, 1, 17, 0)),
    ("0 0 1 * *", dt(2026, 1, 15), dt(2026, 2, 1)),
    ("0 0 31 * *", dt(2026, 4, 1), dt(2026, 5, 31)),
    ("0 0 29 2 *", dt(2026, 3, 1), dt(2028, 2, 29)),
    ("0 12 * JAN,jul *", dt(2026, 2, 1), dt(2026, 7, 1, 12, 0)),
    ("*/15 9-17 * * MON-FRI", dt(2026, 12, 25, 17, 50), dt(2026, 12, 28, 9, 0)),
    ("0 0 * * 7", dt(2026, 12, 23), dt(2026, 12, 27)),
    ("0 0 * * 0", dt(2026, 12, 23), dt(2026, 12, 27)),
    ("0 0 * * fri-SAT", dt(2026, 12, 23), dt(2026, 12, 25)),
    ("0 0 * * 5-7", dt(2026, 12, 26, 1), dt(2026, 12, 27)),
])
def test_basic(expr, after, want):
    assert next_run(expr, after) == want


def test_dom_or_dow_when_both_restricted():
    # 2026-12-23 수. 13일 또는 금요일
    assert next_run("0 0 13 * FRI", dt(2026, 12, 23)) == dt(2026, 12, 25)
    assert next_run("0 0 13 * FRI", dt(2027, 1, 9)) == dt(2027, 1, 13)
    # 30일 또는 월요일: 2월엔 30일이 없어도 월요일이 있음
    assert next_run("0 0 30 2 MON", dt(2027, 2, 1)) == dt(2027, 2, 8)


def test_dom_and_dow_when_one_starts_with_star():
    # 홀수 일 그리고 월요일. 2026-12-28 월(짝수) 건너뛰고 2027-01-11 월(홀수)
    assert next_run("0 0 */2 * MON", dt(2026, 12, 23)) == dt(2027, 1, 11)
    # 1일 그리고 (일·화·목·토)
    assert next_run("0 0 1 * */2", dt(2026, 12, 23)) == dt(2027, 4, 1)  # 2027-04-01 목


def test_whitespace_and_macros():
    assert next_run("  0   0\t1 1 *  ", dt(2026, 6, 1)) == dt(2027, 1, 1)
    assert next_run("@yearly", dt(2026, 6, 1)) == dt(2027, 1, 1)
    assert next_run("@ANNUALLY", dt(2026, 6, 1)) == dt(2027, 1, 1)
    assert next_run("@monthly", dt(2026, 6, 1)) == dt(2026, 7, 1)
    assert next_run("@weekly", dt(2026, 12, 23)) == dt(2026, 12, 27)
    assert next_run("@daily", dt(2026, 12, 23, 0, 0)) == dt(2026, 12, 24)
    assert next_run("@midnight", dt(2026, 12, 23, 5)) == dt(2026, 12, 24)
    assert next_run("@hourly", dt(2026, 12, 23, 5, 0)) == dt(2026, 12, 23, 6, 0)


@pytest.mark.parametrize("expr", [
    "* * * *", "* * * * * *", "", "60 * * * *", "* 24 * * *", "* * 0 * *", "* * 32 * *",
    "* * * 13 *", "* * * * 8", "1,,2 * * * *", "5-1 * * * *", "*/0 * * * *", "*/x * * * *",
    "a * * * *", "0 0 * * SAT-SUN", "* * * FOO *", "* * * * MONDAY", "1.5 * * * *", "-1 * * * *", "@reboot", "@every",
    "*/-1 * * * *",
])
def test_invalid(expr):
    with pytest.raises(ValueError):
        next_run(expr, dt(2026, 1, 1))


def test_no_match_within_8_years():
    with pytest.raises(ValueError):
        next_run("0 0 30 2 *", dt(2026, 1, 1))
    with pytest.raises(ValueError):
        next_run("0 0 31 4,6,9,11 *", dt(2026, 1, 1))


def test_aware_rejected():
    with pytest.raises(ValueError):
        next_run("* * * * *", dt(2026, 1, 1, tzinfo=timezone.utc))


def test_result_has_no_seconds():
    r = next_run("* * * * *", dt(2026, 1, 1, 0, 0, 59, 123))
    assert (r.second, r.microsecond, r.tzinfo) == (0, 0, None)
