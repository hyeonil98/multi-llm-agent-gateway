from datetime import datetime as dt
from datetime import timedelta

import pytest
from recur import Zone, expand

UTC = Zone(0)
# 중부유럽 2026~2027: 3월 마지막 일요일 01:00 UTC 에 +2, 10월 마지막 일요일 01:00 UTC 에 +1
CET = Zone(60, [(dt(2026, 3, 29, 1), 120), (dt(2026, 10, 25, 1), 60), (dt(2027, 3, 28, 1), 120)])
NY = Zone(-300, [(dt(2026, 3, 8, 7), -240), (dt(2026, 11, 1, 6), -300)])


def days(*a, **kw):
    return [(d.month, d.day) for d in expand(*a, **kw)]


@pytest.mark.parametrize("zone,local,want", [
    (CET, dt(2026, 1, 1, 12), dt(2026, 1, 1, 11)), (CET, dt(2026, 7, 1, 12), dt(2026, 7, 1, 10)),
    (CET, dt(2026, 12, 1, 12), dt(2026, 12, 1, 11)), (CET, dt(2028, 1, 1, 12), dt(2028, 1, 1, 10)),
    (CET, dt(2026, 3, 29, 1, 59), dt(2026, 3, 29, 0, 59)),
    (CET, dt(2026, 3, 29, 2), dt(2026, 3, 29, 1)),            # 없는 시각
    (CET, dt(2026, 3, 29, 2, 30), dt(2026, 3, 29, 1, 30)),
    (CET, dt(2026, 3, 29, 3), dt(2026, 3, 29, 1)),
    (CET, dt(2026, 10, 25, 1, 59), dt(2026, 10, 24, 23, 59)),
    (CET, dt(2026, 10, 25, 2), dt(2026, 10, 25, 0)),          # 두 번 나타나는 시각
    (CET, dt(2026, 10, 25, 2, 59), dt(2026, 10, 25, 0, 59)),
    (CET, dt(2026, 10, 25, 3), dt(2026, 10, 25, 2)),
    (NY, dt(2026, 3, 8, 1, 59), dt(2026, 3, 8, 6, 59)), (NY, dt(2026, 3, 8, 2, 15), dt(2026, 3, 8, 7, 15)),
    (NY, dt(2026, 3, 8, 3), dt(2026, 3, 8, 7)), (NY, dt(2026, 11, 1, 1, 30), dt(2026, 11, 1, 5, 30)),
    (NY, dt(2026, 11, 1, 2), dt(2026, 11, 1, 7)), (UTC, dt(2026, 1, 1), dt(2026, 1, 1)),
])
def test_to_utc(zone, local, want):
    assert zone.to_utc(local) == want


def test_daily_keeps_local_time_across_transition():
    got = expand(dt(2026, 3, 28, 2, 30), "DAILY", CET, count=3)
    assert got == [dt(2026, 3, 28, 1, 30), dt(2026, 3, 29, 1, 30), dt(2026, 3, 30, 0, 30)]
    got = expand(dt(2026, 10, 24, 2, 30), "DAILY", CET, count=3)
    assert got == [dt(2026, 10, 24, 0, 30), dt(2026, 10, 25, 0, 30), dt(2026, 10, 26, 1, 30)]


def test_daily_interval_and_filters():
    s = dt(2026, 1, 30, 9)  # 금
    assert days(s, "DAILY", UTC, interval=3, count=3) == [(1, 30), (2, 2), (2, 5)]
    assert days(s, "DAILY", UTC, interval=2, by_weekday=(0, 1), count=3) == [(2, 3), (2, 9), (2, 17)]
    assert days(s, "DAILY", UTC, by_month_day=(-1, 1), count=4) == [(1, 31), (2, 1), (2, 28), (3, 1)]


def test_weekly_starts_on_monday():
    s = dt(2026, 1, 7, 9)  # 수
    assert days(s, "WEEKLY", UTC, count=2) == [(1, 7), (1, 14)]
    assert days(s, "WEEKLY", UTC, interval=2, by_weekday=(6, 0, 2), count=5) == [
        (1, 7), (1, 11), (1, 19), (1, 21), (1, 25)]
    sunday = dt(2026, 1, 11, 9)
    assert days(sunday, "WEEKLY", UTC, interval=2, by_weekday=(0, 6), count=3) == [(1, 11), (1, 19), (1, 25)]
    # start 가 규칙에 맞지 않으면 들어가지 않는다
    assert days(s, "WEEKLY", UTC, by_weekday=(1,), count=2) == [(1, 13), (1, 20)]


def test_monthly_skips_missing_days():
    s = dt(2026, 1, 31, 9)
    assert days(s, "MONTHLY", UTC, count=4) == [(1, 31), (3, 31), (5, 31), (7, 31)]
    assert days(s, "MONTHLY", UTC, by_month_day=(-1,), count=3) == [(1, 31), (2, 28), (3, 31)]
    assert days(s, "MONTHLY", UTC, by_month_day=(30, -1), count=5) == [(1, 31), (2, 28), (3, 30), (3, 31), (4, 30)]
    assert days(s, "MONTHLY", UTC, by_month_day=(-31,), count=3) == [(3, 1), (5, 1), (7, 1)]
    leap = expand(dt(2026, 2, 1), "MONTHLY", UTC, interval=12, by_month_day=(29,), count=2)
    assert leap == [dt(2028, 2, 29), dt(2032, 2, 29)]


def test_monthly_nth_weekday():
    s = dt(2026, 1, 1, 9)
    assert days(s, "MONTHLY", UTC, by_weekday=((2, 1),), count=3) == [(1, 13), (2, 10), (3, 10)]
    assert days(s, "MONTHLY", UTC, by_weekday=((-1, 4),), count=3) == [(1, 30), (2, 27), (3, 27)]
    assert days(s, "MONTHLY", UTC, by_weekday=((5, 4),), count=2) == [(1, 30), (5, 29)]
    assert days(s, "MONTHLY", UTC, by_weekday=((-5, 4),), count=2) == [(1, 2), (5, 1)]
    assert days(s, "MONTHLY", UTC, by_weekday=((1, 0), 6), count=5) == [(1, 4), (1, 5), (1, 11), (1, 18), (1, 25)]
    # 13일의 금요일
    assert days(s, "MONTHLY", UTC, by_month_day=(13,), by_weekday=(4,), count=3) == [(2, 13), (3, 13), (11, 13)]
    assert days(s, "MONTHLY", UTC, by_month_day=(1, 2, 3), by_weekday=((1, 4),), count=2) == [(1, 2), (4, 3)]


def test_set_pos_counts_before_dropping_early_days():
    weekdays = (0, 1, 2, 3, 4)
    assert expand(dt(2026, 1, 1, 9), "MONTHLY", Zone(540), by_weekday=weekdays, by_set_pos=(-1,), count=2) == [
        dt(2026, 1, 30), dt(2026, 2, 27)]
    s = dt(2026, 1, 15, 9)
    assert days(s, "MONTHLY", UTC, by_weekday=weekdays, by_set_pos=(1,), count=2) == [(2, 2), (3, 2)]
    assert days(s, "MONTHLY", UTC, by_weekday=weekdays, by_set_pos=(-1, 1, 22, 40), count=4) == [
        (1, 30), (2, 2), (2, 27), (3, 2)]
    wed = dt(2026, 1, 7, 9)
    assert days(wed, "WEEKLY", UTC, by_weekday=(0, 2, 4), by_set_pos=(2,), count=2) == [(1, 7), (1, 14)]
    assert days(wed, "WEEKLY", UTC, by_weekday=(0, 2, 4), by_set_pos=(1,), count=2) == [(1, 12), (1, 19)]


def test_same_day_earlier_time_is_not_dropped():
    # 비교는 날짜가 아니라 시각이지만, 일정은 항상 start 와 같은 시각이라 그날은 들어간다
    assert days(dt(2026, 1, 5, 23, 59, 59), "WEEKLY", UTC, by_weekday=(0,), count=1) == [(1, 5)]


def test_until_is_inclusive_utc():
    s = dt(2026, 3, 28, 0, 30)
    assert days(s, "DAILY", CET, until=dt(2026, 3, 29, 22, 30)) == [(3, 27), (3, 28), (3, 29)]
    assert days(s, "DAILY", CET, until=dt(2026, 3, 29, 22, 29, 59)) == [(3, 27), (3, 28)]
    assert days(s, "DAILY", CET, until=dt(2026, 3, 29, 22, 30), count=2) == [(3, 27), (3, 28)]
    assert expand(s, "DAILY", CET, until=dt(2026, 3, 1)) == []


def test_exdates_after_count():
    s = dt(2026, 3, 28, 2, 30)
    ex = [dt(2026, 3, 29, 2, 30), dt(2026, 3, 30, 2, 31), dt(2026, 4, 30, 2, 30)]
    assert expand(s, "DAILY", CET, count=3, exdates=ex) == [dt(2026, 3, 28, 1, 30), dt(2026, 3, 30, 0, 30)]
    # 바뀐 뒤의 시각(03:30)으로는 빠지지 않는다
    assert len(expand(s, "DAILY", CET, count=3, exdates=[dt(2026, 3, 29, 3, 30)])) == 3
    assert expand(s, "DAILY", CET, count=1, exdates=[s]) == []
    # 한 기간 안에서 count 가 차도 뺀 만큼 더 채우지 않는다
    first = dt(2026, 1, 1, 9)
    assert days(first, "MONTHLY", UTC, by_month_day=(1, 2, 3), count=2, exdates=[first]) == [(1, 2)]


def test_ends_even_if_nothing_matches():
    s = dt(2026, 1, 1)
    assert expand(s, "MONTHLY", UTC, interval=12, by_month_day=(-31,), by_weekday=((5, 0),), count=1) == []
    assert expand(dt(2026, 2, 1), "MONTHLY", UTC, interval=12, by_month_day=(30,), count=1) == []
    assert expand(s, "DAILY", UTC, count=0) == []
    got = expand(s, "MONTHLY", UTC, interval=12, count=99)
    assert len(got) == 50 and got[-1] == dt(2075, 1, 1)
    assert expand(dt(2026, 12, 31), "WEEKLY", UTC, by_weekday=(0, 6), until=dt(2999, 1, 1))[-1] == dt(2075, 12, 30)


@pytest.mark.parametrize("freq,kw", [
    ("YEARLY", {}), ("daily", {}), ("DAILY", dict(interval=0)), ("DAILY", dict(count=-1)),
    ("DAILY", dict(count=None)), ("MONTHLY", dict(by_month_day=(0,))), ("MONTHLY", dict(by_month_day=(32,))),
    ("MONTHLY", dict(by_month_day=(-32,))), ("WEEKLY", dict(by_weekday=(7,))), ("WEEKLY", dict(by_weekday=(-1,))),
    ("MONTHLY", dict(by_weekday=((0, 1),))), ("MONTHLY", dict(by_weekday=((6, 1),))),
    ("MONTHLY", dict(by_weekday=((1, 7),))), ("WEEKLY", dict(by_weekday=((1, 1),))),
    ("DAILY", dict(by_weekday=((1, 1),))), ("WEEKLY", dict(by_month_day=(1,))),
    ("DAILY", dict(by_weekday=(1,), by_set_pos=(1,))), ("MONTHLY", dict(by_set_pos=(1,))),
    ("MONTHLY", dict(by_weekday=(1,), by_set_pos=(1, 0))),
])
def test_errors(freq, kw):
    with pytest.raises(ValueError):
        expand(dt(2026, 1, 1), freq, UTC, **{"count": 1, **kw})


def test_against_day_by_day_check():
    """기간을 만들지 않고 날마다 규칙을 따져 보는 단순한 방법과 비교한다."""
    s = dt(2026, 2, 11, 2, 30)
    end = dt(2027, 6, 1)
    for interval in (1, 2, 3):
        want = []
        d = s
        while d < end:
            months = (d.year - s.year) * 12 + d.month - s.month
            last_week = (d + timedelta(days=7)).month != d.month
            if months % interval == 0 and (d.day == 11 or d.weekday() == 6) and (last_week or d.day == 11):
                want.append(CET.to_utc(d))
            d += timedelta(days=1)
        a = expand(s, "MONTHLY", CET, interval=interval, by_weekday=((-1, 6),), until=end)
        b = expand(s, "MONTHLY", CET, interval=interval, until=end)
        assert sorted(set(a) | set(b)) == want
