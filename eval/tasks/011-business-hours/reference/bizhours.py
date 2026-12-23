from datetime import date, datetime, time, timedelta

BLOCKS = ((time(9), time(12)), (time(13), time(18)))


def _check(dt: datetime) -> None:
    if not isinstance(dt, datetime):
        raise TypeError("datetime required")
    if dt.tzinfo is not None:
        raise ValueError("naive datetime required")
    if dt.microsecond:
        raise ValueError("microsecond must be 0")


def _blocks(day: date, holidays):
    if day.weekday() >= 5 or day in holidays:
        return
    for a, b in BLOCKS:
        yield datetime.combine(day, a), datetime.combine(day, b)


def business_seconds(start: datetime, end: datetime, holidays=frozenset()) -> int:
    _check(start)
    _check(end)
    if end < start:
        return -business_seconds(end, start, holidays)
    total = 0
    day = start.date()
    while day <= end.date():
        for a, b in _blocks(day, holidays):
            lo, hi = max(a, start), min(b, end)
            if lo < hi:
                total += int((hi - lo).total_seconds())
        day += timedelta(days=1)
    return total


def add_business_seconds(start: datetime, seconds: int, holidays=frozenset()) -> datetime:
    _check(start)
    if isinstance(seconds, bool) or not isinstance(seconds, int):
        raise TypeError("seconds must be int")
    if seconds < 0:
        raise ValueError("seconds must be >= 0")
    if seconds == 0:
        return start
    remaining = seconds
    day = start.date()
    while True:
        for a, b in _blocks(day, holidays):
            lo = max(a, start)
            if lo >= b:
                continue
            avail = int((b - lo).total_seconds())
            if remaining <= avail:
                return lo + timedelta(seconds=remaining)
            remaining -= avail
        day += timedelta(days=1)
