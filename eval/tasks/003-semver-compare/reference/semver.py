import re

_IDENT = r"[0-9A-Za-z-]+"
_NUM = r"(?:0|[1-9]\d*)"
_PAT = re.compile(rf"({_NUM})\.({_NUM})\.({_NUM})(?:-({_IDENT}(?:\.{_IDENT})*))?(?:\+({_IDENT}(?:\.{_IDENT})*))?")


def _parse(v: str):
    m = _PAT.fullmatch(v)
    if not m:
        raise ValueError(f"invalid version: {v!r}")
    pre = m.group(4).split(".") if m.group(4) else []
    for p in pre:
        if p.isdigit() and len(p) > 1 and p[0] == "0":
            raise ValueError(f"leading zero in prerelease: {v!r}")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))), pre


def _cmp(x, y) -> int:
    return (x > y) - (x < y)


def compare(a: str, b: str) -> int:
    (ca, pa), (cb, pb) = _parse(a), _parse(b)
    if ca != cb:
        return _cmp(ca, cb)
    if not pa or not pb:
        return _cmp(not pa, not pb)  # 없는 쪽이 높다
    for x, y in zip(pa, pb, strict=False):
        if x == y:
            continue
        xd, yd = x.isdigit(), y.isdigit()
        if xd and yd:
            return _cmp(int(x), int(y))
        if xd != yd:
            return -1 if xd else 1
        return _cmp(x, y)
    return _cmp(len(pa), len(pb))
