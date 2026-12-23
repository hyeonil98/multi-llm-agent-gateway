from datetime import datetime, timedelta

MONTHS = {n: i for i, n in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}
DAYS = {n: i for i, n in enumerate("SUN MON TUE WED THU FRI SAT".split())}
FIELDS = [(0, 59, {}), (0, 23, {}), (1, 31, {}), (1, 12, MONTHS), (0, 7, DAYS)]
MACROS = {"@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *", "@monthly": "0 0 1 * *",
          "@weekly": "0 0 * * 0", "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@hourly": "0 * * * *"}


def _num(tok: str, lo: int, hi: int, names: dict) -> int:
    up = tok.upper()
    if up in names:
        return names[up]
    if not tok.isdigit():
        raise ValueError(f"bad value: {tok!r}")
    v = int(tok)
    if not lo <= v <= hi:
        raise ValueError(f"out of range: {v}")
    return v


def _field(text: str, lo: int, hi: int, names: dict) -> set[int]:
    out: set[int] = set()
    for part in text.split(","):
        if not part:
            raise ValueError("empty item")
        base, sep, step_s = part.partition("/")
        step = 1
        if sep:
            if not step_s.isdigit() or int(step_s) < 1:
                raise ValueError(f"bad step: {part!r}")
            step = int(step_s)
        if base == "*":
            a, b = lo, hi
        elif "-" in base:
            x, _, y = base.partition("-")
            a, b = _num(x, lo, hi, names), _num(y, lo, hi, names)
            if a > b:
                raise ValueError(f"bad range: {base!r}")
        else:
            a = _num(base, lo, hi, names)
            b = hi if sep else a
        out.update(range(a, b + 1, step))
    return out


def next_run(expr: str, after: datetime) -> datetime:
    if after.tzinfo is not None:
        raise ValueError("after must be naive")
    expr = expr.strip()
    if expr.startswith("@"):
        if expr.lower() not in MACROS:
            raise ValueError(f"unknown macro: {expr}")
        expr = MACROS[expr.lower()]
    parts = expr.split()
    if len(parts) != 5:
        raise ValueError("need 5 fields")
    minutes, hours, doms, months, dows = (_field(p, lo, hi, n) for p, (lo, hi, n) in zip(parts, FIELDS, strict=True))
    if 7 in dows:
        dows = (dows - {7}) | {0}
    dom_star, dow_star = parts[2].startswith("*"), parts[4].startswith("*")
    hours_s, minutes_s = sorted(hours), sorted(minutes)

    start = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
    day = start.date()
    end = day.replace(year=day.year + 8) if not (day.month == 2 and day.day == 29) \
        else day.replace(year=day.year + 8, day=28)
    while day <= end:
        if day.month in months:
            dom_ok = day.day in doms
            dow_ok = (day.weekday() + 1) % 7 in dows
            if (dom_ok and dow_ok) if (dom_star or dow_star) else (dom_ok or dow_ok):
                first = day == start.date()
                for h in hours_s:
                    if first and h < start.hour:
                        continue
                    for m in minutes_s:
                        if first and h == start.hour and m < start.minute:
                            continue
                        return datetime(day.year, day.month, day.day, h, m)
        day += timedelta(days=1)
    raise ValueError("no matching time within 8 years")
