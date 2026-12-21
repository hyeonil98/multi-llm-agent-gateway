import re

_TOKEN = re.compile(r"\s*(?:(\d+\.\d+|\d+)|(.))")


def _tokens(expr: str) -> list:
    out, pos = [], 0
    expr = expr.rstrip(" \t")
    while pos < len(expr):
        m = _TOKEN.match(expr, pos)
        num, op = m.groups()
        if num is not None:
            if out and isinstance(out[-1], (int, float)):
                raise ValueError("two numbers in a row")
            nxt = expr[m.end():m.end() + 1]
            if nxt == "." or nxt.isdigit():
                raise ValueError("bad number")
            out.append(float(num) if "." in num else int(num))
        elif op in "+-*/()":
            out.append(op)
        else:
            raise ValueError(f"unexpected {op!r}")
        pos = m.end()
    return out


def evaluate(expr: str):
    toks = _tokens(expr)
    i = 0

    def peek():
        return toks[i] if i < len(toks) else None

    def take():
        nonlocal i
        i += 1
        return toks[i - 1]

    def expr_():
        v = term()
        while peek() in ("+", "-"):
            op = take()
            r = term()
            v = v + r if op == "+" else v - r
        return v

    def term():
        v = unary()
        while peek() in ("*", "/"):
            op = take()
            r = unary()
            v = v * r if op == "*" else v / r
        return v

    def unary():
        if peek() in ("+", "-"):
            op = take()
            v = unary()
            return v if op == "+" else -v
        return atom()

    def atom():
        t = peek()
        if isinstance(t, (int, float)) and not isinstance(t, bool):
            take()
            v = t
        elif t == "(":
            take()
            v = expr_()
            if take_if(")") is None:
                raise ValueError("missing )")
        else:
            raise ValueError("expected number or (")
        if isinstance(peek(), (int, float)) or peek() == "(":
            raise ValueError("implicit multiplication")
        return v

    def take_if(x):
        if peek() == x:
            return take()
        return None

    if not toks:
        raise ValueError("empty")
    v = expr_()
    if i != len(toks):
        raise ValueError("trailing input")
    return v
