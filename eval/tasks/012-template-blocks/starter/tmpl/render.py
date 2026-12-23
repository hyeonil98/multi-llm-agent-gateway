import html
import re

from tmpl.errors import TemplateError
from tmpl.lexer import tokenize

PATH = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)*")
FILTERS = {"raw"}
MISSING = object()


def lookup(context: dict, path: str):
    """점으로 이은 경로를 찾는다. dict 는 키, 리스트·튜플은 숫자 위치, 그 밖은 속성. 없으면 MISSING."""
    value = context
    for part in path.split("."):
        if isinstance(value, dict):
            value = value.get(part, MISSING)
        elif isinstance(value, (list, tuple)) and part.isdigit():
            value = value[int(part)] if int(part) < len(value) else MISSING
        else:
            value = getattr(value, part, MISSING)
        if value is MISSING:
            return MISSING
    return value


def parse_var(expr: str, line: int) -> tuple[str, str | None]:
    path, _, filt = expr.partition("|")
    path, filt = path.strip(), filt.strip() if _ else None
    if not PATH.fullmatch(path):
        raise TemplateError(f"bad variable: {expr!r}", line)
    if filt is not None and filt not in FILTERS:
        raise TemplateError(f"unknown filter: {filt!r}", line)
    return path, filt


def show(value, filt: str | None) -> str:
    if value is MISSING or value is None:
        return ""
    s = str(value)
    return s if filt == "raw" else html.escape(s, quote=True)


def render(template: str, context: dict) -> str:
    out: list[str] = []
    for kind, value, line in tokenize(template):
        if kind == "text":
            out.append(value)
        else:
            path, filt = parse_var(value, line)
            out.append(show(lookup(context, path), filt))
    return "".join(out)
