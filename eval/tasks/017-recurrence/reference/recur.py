from calendar import monthrange
from datetime import date, datetime, timedelta


class Zone:
    def __init__(self, offset: int, transitions=()):
        self.offset = offset
        self.transitions = list(transitions)

    def to_utc(self, local: datetime) -> datetime:
        before = self.offset
        for at, after in self.transitions:
            # 직전 오프셋으로 계산해서 전환 전이면 그 값이 답이다 (두 번 나타나면 먼저 오는 쪽)
            utc = local - timedelta(minutes=before)
            if utc < at:
                return utc
            # 앞으로 돌린 틈에 빠진 시각: 새 오프셋으로는 전환 전, 옛 오프셋으로는 전환 후
            if local - timedelta(minutes=after) < at:
                return utc
            before = after
        return local - timedelta(minutes=before)


def _check(freq, interval, month_days, weekdays, set_pos, count, until):
    def need(ok, msg):
        if not ok:
            raise ValueError(msg)

    need(freq in ("DAILY", "WEEKLY", "MONTHLY"), f"bad freq: {freq!r}")
    need(interval >= 1, "interval must be >= 1")
    need(count is not None or until is not None, "count or until required")
    need(count is None or count >= 0, "count must be >= 0")
    need(all(d and -31 <= d <= 31 for d in month_days), "bad by_month_day")
    for w in weekdays:
        n, wd = w if isinstance(w, tuple) else (1, w)
        need(0 <= wd <= 6 and n and -5 <= n <= 5, f"bad weekday: {w!r}")
        need(freq == "MONTHLY" or not isinstance(w, tuple), "nth weekday needs MONTHLY")
    need(all(set_pos) if set_pos else True, "by_set_pos must not be 0")
    need(not (freq == "WEEKLY" and month_days), "by_month_day not allowed with WEEKLY")
    need(not (freq == "DAILY" and set_pos), "by_set_pos not allowed with DAILY")
    need(not set_pos or month_days or weekdays, "by_set_pos needs a by_* rule")


def _periods(first: date, freq, interval, end_year):
    if freq == "MONTHLY":
        m = first.year * 12 + first.month - 1
        while m // 12 < end_year:
            y, mon = m // 12, m % 12 + 1
            yield [date(y, mon, d) for d in range(1, monthrange(y, mon)[1] + 1)]
            m += interval
        return
    size = 7 if freq == "WEEKLY" else 1
    day = first - timedelta(days=first.weekday()) if freq == "WEEKLY" else first
    while day.year < end_year:
        yield [day + timedelta(days=i) for i in range(size)]
        day += timedelta(days=size * interval)


def _matches(day, month_days, weekdays):
    last = monthrange(day.year, day.month)[1]
    if month_days and day.day not in month_days and day.day - last - 1 not in month_days:
        return False
    if not weekdays:
        return True
    wd = day.weekday()
    nth, nth_back = (day.day - 1) // 7 + 1, -((last - day.day) // 7 + 1)
    return wd in weekdays or (nth, wd) in weekdays or (nth_back, wd) in weekdays


def expand(start: datetime, freq: str, zone: Zone, *, interval=1, by_month_day=(), by_weekday=(),
           by_set_pos=(), count=None, until=None, exdates=()) -> list[datetime]:
    month_days, weekdays = set(by_month_day), {tuple(w) if isinstance(w, list) else w for w in by_weekday}
    _check(freq, interval, month_days, weekdays, by_set_pos, count, until)
    if not month_days and not weekdays:
        if freq == "WEEKLY":
            weekdays = {start.weekday()}
        elif freq == "MONTHLY":
            month_days = {start.day}
    skip, end_year = set(exdates), start.year + 50
    found = []  # (UTC, 현지)
    for period in _periods(start.date(), freq, interval, end_year):
        if count is not None and len(found) >= count:
            break
        days = [d for d in period if _matches(d, month_days, weekdays)]
        if by_set_pos:
            picked = {p - 1 if p > 0 else len(days) + p for p in by_set_pos}
            days = [d for i, d in enumerate(days) if i in picked]
        for d in days:
            local = datetime.combine(d, start.time())
            if local < start or d.year >= end_year:
                continue
            utc = zone.to_utc(local)
            if until is not None and utc > until:
                found = found[:count]
                return [u for u, loc in found if loc not in skip]
            found.append((utc, local))
    return [u for u, loc in found[:count] if loc not in skip]
