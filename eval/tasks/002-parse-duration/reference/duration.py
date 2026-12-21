import re

_PAT = re.compile(r"(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?")


def parse_duration(text: str) -> int:
    s = text.strip().lower()
    m = _PAT.fullmatch(s)
    if not s or not m or not any(m.groups()):
        raise ValueError(f"invalid duration: {text!r}")
    d, h, mi, se = (int(g) if g else 0 for g in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se
