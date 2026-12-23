import operator
import re
from dataclasses import dataclass
from fractions import Fraction

CELL = re.compile(r"([A-Z]{1,2})([1-9][0-9]*)")
NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")
_REF = r"\$?[A-Z]{1,2}\$?[1-9][0-9]*(?![0-9])"
TOKEN = re.compile(rf'(?P<ws>\s+)|(?P<str>"[^"]*")|(?P<range>{_REF}:{_REF})|(?P<ref>{_REF})|(?P<bad>#REF!)'
                   r"|(?P<num>[0-9]+(?:\.[0-9]+)?)|(?P<name>[A-Z]+)|(?P<op><>|<=|>=|[-+*/()=<>,])")
REF_PARTS = re.compile(r"(\$?)([A-Z]+)(\$?)([0-9]+)")
COMPARE = {"=": operator.eq, "<>": operator.ne, "<": operator.lt, "<=": operator.le,
           ">": operator.gt, ">=": operator.ge}
MAX_COL = 26 + 26 * 26


@dataclass(frozen=True)
class Err:
    code: str


class _ParseError(Exception):
    pass


def _col(name: str) -> int:
    n = 0
    for c in name:
        n = n * 26 + ord(c) - 64
    return n


def _col_name(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(name: str) -> tuple[int, int]:
    m = CELL.fullmatch(name) if isinstance(name, str) else None
    if not m:
        raise ValueError(f"bad cell: {name!r}")
    return int(m[2]), _col(m[1])


def _point(ref: str) -> tuple[int, int]:
    _, c, _, r = REF_PARTS.fullmatch(ref).groups()
    return int(r), _col(c)


def _with_row(ref: str, row: int) -> str:
    d1, c, d2, _ = REF_PARTS.fullmatch(ref).groups()
    return f"{d1}{c}{d2}{row}"


def _tokens(src: str):
    out, i = [], 0
    while i < len(src):
        m = TOKEN.match(src, i)
        if not m:
            raise _ParseError
        out.append((m.lastgroup, m.group()))
        i = m.end()
    return out


class _Parser:
    def __init__(self, toks):
        self.toks = [t for t in toks if t[0] != "ws"] + [("end", "")]
        self.i = 0

    def next(self):
        self.i += 1
        return self.toks[self.i - 1]

    def op(self, *ops):
        kind, text = self.toks[self.i]
        if kind == "op" and text in ops:
            self.i += 1
            return text
        return None

    def need(self, op):
        if not self.op(op):
            raise _ParseError

    def parse(self):
        e = self.compare()
        if self.next()[0] != "end":
            raise _ParseError
        return e

    def compare(self):
        a = self.sum()
        op = self.op(*COMPARE)
        return ("bin", op, a, self.sum()) if op else a

    def sum(self):
        a = self.term()
        while op := self.op("+", "-"):
            a = ("bin", op, a, self.term())
        return a

    def term(self):
        a = self.unary()
        while op := self.op("*", "/"):
            a = ("bin", op, a, self.unary())
        return a

    def unary(self):
        if self.op("-"):
            return ("bin", "-", ("val", Fraction(0)), self.unary())
        kind, text = self.next()
        if kind == "num":
            return ("val", Fraction(text))
        if kind == "str":
            return ("val", text[1:-1])
        if kind == "bad":
            return ("val", Err("#REF!"))
        if kind == "ref":
            return ("ref", _point(text))
        if kind == "op" and text == "(":
            e = self.compare()
            self.need(")")
            return e
        if kind == "name":
            return self.call(text)
        raise _ParseError

    def call(self, name):
        self.need("(")
        agg = name in ("SUM", "MIN", "MAX", "COUNT")
        args = []
        while True:
            if agg and self.toks[self.i][0] == "range":
                a, b = map(_point, self.next()[1].split(":"))
                args.append(("range", min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])))
            else:
                args.append(self.compare())
            if self.op(")"):
                break
            self.need(",")
        if not agg and len(args) != {"IF": 3, "IFERROR": 2}.get(name):
            raise _ParseError
        return ("call", name, args)


def _walk(e):
    if e[0] in ("ref", "range"):
        yield e
    elif e[0] == "bin":
        yield from _walk(e[2])
        yield from _walk(e[3])
    elif e[0] == "call":
        for a in e[2]:
            yield from _walk(a)


def _numbers(vals):
    """연산 규칙: 첫 오류 → 글이 있으면 #VALUE! → 빈 셀은 0"""
    for v in vals:
        if isinstance(v, Err):
            return v
    if any(isinstance(v, str) for v in vals):
        return Err("#VALUE!")
    return [Fraction(0) if v is None else v for v in vals]


class Sheet:
    def __init__(self):
        self._raw: dict[tuple[int, int], str] = {}
        self._values = None

    def set(self, cell: str, raw: str) -> None:
        self._put(_cell(cell), raw)

    def _put(self, key, raw):
        self._values = None
        if raw:
            self._raw[key] = raw
        else:
            self._raw.pop(key, None)

    def raw(self, cell: str) -> str:
        return self._raw.get(_cell(cell), "")

    def get(self, cell: str):
        key = _cell(cell)
        if self._values is None:
            self._recalc()
        return self._values.get(key)

    # ---------------------------------------------------------------- 계산

    def _recalc(self):
        vals, asts = {}, {}
        for key, raw in self._raw.items():
            if raw[0] == "=":
                try:
                    asts[key] = _Parser(_tokens(raw[1:])).parse()
                except _ParseError:
                    vals[key] = Err("#PARSE!")
            else:
                vals[key] = Fraction(raw) if NUMBER.fullmatch(raw) else raw
        self._values = vals
        deps = {k: [d for e in _walk(a) for d in self._cells(e) if d in asts] for k, a in asts.items()}
        for group in _components(deps):
            if len(group) > 1 or group[0] in deps[group[0]]:
                vals.update(dict.fromkeys(group, Err("#CYCLE!")))
            else:
                v = self._eval(asts[group[0]])
                vals[group[0]] = Fraction(0) if v is None else v

    def _cells(self, e):
        if e[0] == "ref":
            return [e[1]]
        _, r1, c1, r2, c2 = e
        if (r2 - r1 + 1) * (c2 - c1 + 1) <= len(self._raw):
            return [(r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]
        return sorted((r, c) for r, c in self._raw if r1 <= r <= r2 and c1 <= c <= c2)

    def _eval(self, e):
        kind = e[0]
        if kind == "val":
            return e[1]
        if kind == "ref":
            return self._values.get(e[1])
        if kind == "bin":
            nums = _numbers([self._eval(e[2]), self._eval(e[3])])
            if isinstance(nums, Err):
                return nums
            a, b = nums
            if e[1] in COMPARE:
                return Fraction(COMPARE[e[1]](a, b))
            if e[1] == "/":
                return a / b if b else Err("#DIV/0!")
            return {"+": operator.add, "-": operator.sub, "*": operator.mul}[e[1]](a, b)
        _, name, args = e
        if name == "IFERROR":
            v = self._eval(args[0])
            return self._eval(args[1]) if isinstance(v, Err) else v
        if name == "IF":
            cond = _numbers([self._eval(args[0])])
            return cond if isinstance(cond, Err) else self._eval(args[1] if cond[0] else args[2])
        vals = []
        for a in args:
            if a[0] == "range":
                got = (self._values.get(k) for k in self._cells(a))
                vals += [v for v in got if v is not None and not isinstance(v, str)]
            else:
                vals.append(self._eval(a))
        nums = _numbers(vals)
        if isinstance(nums, Err):
            return nums
        if name == "COUNT":
            return Fraction(len(nums))
        return Fraction({"SUM": sum, "MIN": min, "MAX": max}[name](nums)) if nums else Fraction(0)

    # ---------------------------------------------------------------- 참조 바꾸기

    @staticmethod
    def _rewrite(raw, fix_ref, fix_range):
        if raw[:1] != "=":
            return raw
        try:
            toks = _tokens(raw[1:])
            _Parser(toks).parse()
        except _ParseError:
            return raw
        out = ["="]
        for kind, text in toks:
            if kind == "ref":
                text = fix_ref(text) or "#REF!"
            elif kind == "range":
                text = fix_range(*text.split(":")) or "#REF!"
            out.append(text)
        return "".join(out)

    def copy(self, src: str, dst: str) -> None:
        a, b = _cell(src), _cell(dst)
        dr, dc = b[0] - a[0], b[1] - a[1]

        def ref(text):
            d1, c, d2, r = REF_PARTS.fullmatch(text).groups()
            col = _col(c) + (0 if d1 else dc)
            row = int(r) + (0 if d2 else dr)
            return f"{d1}{_col_name(col)}{d2}{row}" if 1 <= col <= MAX_COL and row >= 1 else None

        def rng(x, y):
            x, y = ref(x), ref(y)
            return f"{x}:{y}" if x and y else None

        self._put(b, self._rewrite(self._raw.get(a, ""), ref, rng))

    def _move_rows(self, move, ref, rng):
        self._raw = {(move(r), c): self._rewrite(raw, ref, rng)
                     for (r, c), raw in self._raw.items() if move(r) is not None}
        self._values = None

    def insert_rows(self, at: int, n: int) -> None:
        if at < 1 or n < 1:
            raise ValueError("at and n must be >= 1")

        def move(r):
            return r + n if r >= at else r

        def ref(t):
            return _with_row(t, move(_point(t)[0]))

        self._move_rows(move, ref, lambda x, y: f"{ref(x)}:{ref(y)}")

    def delete_rows(self, at: int, n: int) -> None:
        if at < 1 or n < 1:
            raise ValueError("at and n must be >= 1")

        def move(r):
            return r if r < at else r - n if r >= at + n else None

        def ref(t):
            r = move(_point(t)[0])
            return _with_row(t, r) if r else None

        def rng(x, y):
            rx, ry = _point(x)[0], _point(y)[0]
            top, bottom = min(rx, ry), max(rx, ry)
            new_top = move(top) or at
            new_bottom = move(bottom) or at - 1
            if new_top > new_bottom:
                return None
            if rx > ry:
                new_top, new_bottom = new_bottom, new_top
            return f"{_with_row(x, new_top)}:{_with_row(y, new_bottom)}"

        self._move_rows(move, ref, rng)


def _components(graph):
    """타잔 알고리즘 (반복문). 의존하는 쪽보다 의존 대상이 먼저 나온다."""
    index, low, stack, on, out = {}, {}, [], set(), []
    for root in graph:
        if root in index:
            continue
        work = [(root, iter(graph[root]))]
        index[root] = low[root] = len(index)
        stack.append(root)
        on.add(root)
        while work:
            v, it = work[-1]
            for w in it:
                if w not in index:
                    index[w] = low[w] = len(index)
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(graph[w])))
                    break
                if w in on:
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == index[v]:
                    group = []
                    while not group or group[-1] != v:
                        group.append(stack.pop())
                        on.discard(group[-1])
                    out.append(group)
    return out
