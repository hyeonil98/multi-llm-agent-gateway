import html
import re

from tmpl.errors import TemplateError
from tmpl.lexer import tokenize

PATH = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)*")
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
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


def lookup_scoped(scopes: list[dict], path: str):
    first = path.split(".", 1)[0]
    for scope in reversed(scopes):
        if isinstance(scope, dict) and first in scope:
            return lookup(scope, path)
    return MISSING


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


def parse(tokens) -> list:
    root: list = []
    stack: list[dict] = []

    def current() -> list:
        if not stack:
            return root
        top = stack[-1]
        return top["else"] if top.get("else") is not None else top["body"]

    for kind, value, line in tokens:
        if kind == "text":
            current().append(("text", value))
        elif kind == "var":
            current().append(("var",) + parse_var(value, line))
        else:
            w = value.split()
            head = w[0] if w else ""
            if head == "if":
                if len(w) == 2:
                    neg, path = False, w[1]
                elif len(w) == 3 and w[1] == "not":
                    neg, path = True, w[2]
                else:
                    raise TemplateError(f"bad if: {value!r}", line)
                if not PATH.fullmatch(path):
                    raise TemplateError(f"bad variable: {path!r}", line)
                node = {"type": "if", "path": path, "neg": neg, "body": [], "else": None, "line": line}
                current().append(node)
                stack.append(node)
            elif head == "else":
                if len(w) != 1 or not stack or stack[-1]["type"] != "if" or stack[-1]["else"] is not None:
                    raise TemplateError("unexpected else", line)
                stack[-1]["else"] = []
            elif head in ("endif", "endfor"):
                want = head[3:]
                if len(w) != 1 or not stack or stack[-1]["type"] != want:
                    raise TemplateError(f"unexpected {head}", line)
                stack.pop()
            elif head == "for":
                if len(w) != 4 or w[2] != "in" or not IDENT.fullmatch(w[1]) or w[1] == "loop" \
                        or not PATH.fullmatch(w[3]):
                    raise TemplateError(f"bad for: {value!r}", line)
                node = {"type": "for", "name": w[1], "path": w[3], "body": [], "line": line}
                current().append(node)
                stack.append(node)
            else:
                raise TemplateError(f"unknown tag: {value!r}", line)
    if stack:
        raise TemplateError(f"unclosed {stack[-1]['type']}", stack[-1]["line"])
    return root


def _render(nodes, scopes, out) -> None:
    for n in nodes:
        if isinstance(n, tuple):
            if n[0] == "text":
                out.append(n[1])
            else:
                out.append(show(lookup_scoped(scopes, n[1]), n[2]))
        elif n["type"] == "if":
            v = lookup_scoped(scopes, n["path"])
            truth = v is not MISSING and bool(v)
            if n["neg"]:
                truth = not truth
            _render(n["body"] if truth else (n["else"] or []), scopes, out)
        else:
            seq = lookup_scoped(scopes, n["path"])
            if seq is MISSING or seq is None:
                continue
            try:
                items = list(seq)
            except TypeError:
                raise TemplateError(f"not iterable: {n['path']}", n["line"]) from None
            for i, item in enumerate(items):
                loop = {"index": i + 1, "first": i == 0, "last": i == len(items) - 1}
                _render(n["body"], scopes + [{n["name"]: item, "loop": loop}], out)


def render(template: str, context: dict) -> str:
    nodes = parse(tokenize(template))
    out: list[str] = []
    _render(nodes, [context], out)
    return "".join(out)
