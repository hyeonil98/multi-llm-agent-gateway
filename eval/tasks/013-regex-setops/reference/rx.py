"""브조조프스키 미분으로 만든 DFA. 상태는 처음 필요할 때 만든다."""

DIGIT = frozenset("0123456789")
WORD = DIGIT | frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_")
QUANT = "*+?{"


class RxError(ValueError):
    def __init__(self, msg: str, pos: int):
        super().__init__(f"{msg} at {pos}")
        self.pos = pos


class _Node:
    __slots__ = ("kind", "x", "y", "null", "next")

    def __init__(self, kind, x, y, null):
        self.kind, self.x, self.y, self.null = kind, x, y, null
        self.next = {}


class _Builder:
    """같은 모양의 노드는 하나만 만든다. 그래야 상태 수가 유한하다."""

    def __init__(self):
        self.pool = {}
        self.empty = self._mk("set", False, frozenset(), False)
        self.eps = self._mk("eps", None, None, True)
        self.full = self._mk("not", self.empty, None, True)

    def _mk(self, kind, x, y, null):
        key = (kind, x, y)
        if key not in self.pool:
            self.pool[key] = _Node(kind, x, y, null)
        return self.pool[key]

    def chars(self, neg, items):
        return self._mk("set", neg, frozenset(items), False)

    def cat(self, a, b):
        if a is self.empty or b is self.empty:
            return self.empty
        if a is self.eps:
            return b
        if b is self.eps:
            return a
        if a.kind == "cat":
            return self.cat(a.x, self.cat(a.y, b))
        return self._mk("cat", a, b, a.null and b.null)

    def star(self, a):
        if a is self.empty or a is self.eps:
            return self.eps
        return a if a.kind == "star" else self._mk("star", a, None, True)

    def neg(self, a):
        return a.x if a.kind == "not" else self._mk("not", a, None, not a.null)

    def _join(self, kind, parts, zero, unit):
        flat = set()
        for p in parts:
            flat |= p.x if p.kind == kind else {p}
        if zero in flat:
            return zero
        flat.discard(unit)
        if not flat:
            return unit
        if len(flat) == 1:
            return flat.pop()
        test = any if kind == "or" else all
        return self._mk(kind, frozenset(flat), None, test(p.null for p in flat))

    def alt(self, *parts):
        return self._join("or", parts, self.full, self.empty)

    def both(self, *parts):
        return self._join("and", parts, self.empty, self.full)

    def repeat(self, a, lo, hi):
        out = self.eps if hi is not None else self.star(a)
        for _ in range((hi or 0) - lo if hi is not None else 0):
            out = self.alt(self.eps, self.cat(a, out))
        for _ in range(lo):
            out = self.cat(a, out)
        return out

    def step(self, n, c):
        got = n.next.get(c)
        if got is not None:
            return got
        k = n.kind
        if k == "set":
            r = self.eps if (c in n.y) != n.x else self.empty
        elif k == "eps":
            r = self.empty
        elif k == "cat":
            r = self.cat(self.step(n.x, c), n.y)
            if n.x.null:
                r = self.alt(r, self.step(n.y, c))
        elif k == "star":
            r = self.cat(self.step(n.x, c), n)
        elif k == "not":
            r = self.neg(self.step(n.x, c))
        elif k == "or":
            r = self.alt(*[self.step(p, c) for p in n.x])
        else:
            r = self.both(*[self.step(p, c) for p in n.x])
        n.next[c] = r
        return r


class _Parser:
    def __init__(self, text, b):
        self.t, self.i, self.b = text, 0, b

    def peek(self):
        return self.t[self.i:self.i + 1]

    def parse(self):
        r = self.alt()
        if self.peek():
            raise RxError("unbalanced )", self.i)
        return r

    def alt(self):
        r = self.inter()
        while self.peek() == "|":
            self.i += 1
            r = self.b.alt(r, self.inter())
        return r

    def inter(self):
        r = self.seq()
        while self.peek() == "&":
            self.i += 1
            r = self.b.both(r, self.seq())
        return r

    def seq(self):
        parts = []
        while self.peek() and self.peek() not in "|&)":
            parts.append(self.unary())
        r = self.b.eps
        for p in reversed(parts):
            r = self.b.cat(p, r)
        return r

    def unary(self):
        if self.peek() == "~":
            pos = self.i
            self.i += 1
            if not self.peek() or self.peek() in "|&)":
                raise RxError("nothing to negate", pos)
            return self.b.neg(self.unary())
        if self.peek() in QUANT:
            raise RxError("nothing to repeat", self.i)
        r = self.atom()
        if self.peek() and self.peek() in QUANT:
            r = self.b.repeat(r, *self.quant())
            if self.peek() and self.peek() in QUANT:
                raise RxError("multiple repeat", self.i)
        return r

    def quant(self):
        c, pos = self.peek(), self.i
        self.i += 1
        if c != "{":
            return {"*": (0, None), "+": (1, None), "?": (0, 1)}[c]
        end = self.t.find("}", self.i)
        parts = self.t[self.i:end].split(",") if end >= 0 else []
        ok = len(parts) in (1, 2) and parts[0] and all(set(p) <= DIGIT for p in parts)
        if not ok:
            raise RxError("bad repeat", pos)
        lo = int(parts[0])
        hi = lo if len(parts) == 1 else int(parts[1]) if parts[1] else None
        if max(lo, hi or 0) > 100 or (hi is not None and lo > hi):
            raise RxError("bad repeat", pos)
        self.i = end + 1
        return lo, hi

    def atom(self):
        c, pos = self.peek(), self.i
        self.i += 1
        if c == "(":
            r = self.alt()
            if self.peek() != ")":
                raise RxError("unclosed (", pos)
            self.i += 1
            return r
        if c == "[":
            return self.char_class(pos)
        if c == ".":
            return self.b.chars(True, ())
        if c == "\\":
            return self.b.chars(False, self.escape(pos))
        return self.b.chars(False, c)

    def escape(self, pos):
        c = self.peek()
        self.i += 1
        if c == "d":
            return DIGIT
        if c == "w":
            return WORD
        if c == "n":
            return frozenset("\n")
        if not c or (c.isascii() and c.isalnum()):
            raise RxError("bad escape", pos)
        return frozenset(c)

    def char_class(self, open_pos):
        neg = self.peek() == "^"
        self.i += neg
        items = set()

        def one():
            pos, c = self.i, self.peek()
            self.i += 1
            return self.escape(pos) if c == "\\" else frozenset(c)

        while True:
            if not self.peek():
                raise RxError("unclosed [", open_pos)
            if self.peek() == "]":
                self.i += 1
                return self.b.chars(neg, items)
            pos, dash = self.i, self.peek() == "-"
            first = pos == open_pos + 1 + neg
            lo = one()
            follow = self.t[self.i:self.i + 2]
            if (dash and first) or len(follow) < 2 or follow[0] != "-" or follow[1] == "]":
                items |= lo
                continue
            self.i += 1
            hi = one()
            if len(lo) > 1 or len(hi) > 1 or min(lo) > min(hi):
                raise RxError("bad range", pos)
            items.update(map(chr, range(ord(min(lo)), ord(min(hi)) + 1)))


class Rx:
    def __init__(self, pattern: str):
        self._b = _Builder()
        self._root = _Parser(pattern, self._b).parse()

    def fullmatch(self, text: str) -> bool:
        n, step = self._root, self._b.step
        for c in text:
            n = n.next.get(c) or step(n, c)
        return n.null

    def _longest(self, text, s):
        n, step, dead, full = self._root, self._b.step, self._b.empty, self._b.full
        best = s if n.null else None
        for j in range(s, len(text)):
            c = text[j]
            n = n.next.get(c) or step(n, c)
            if n is dead:
                break
            if n is full:
                return len(text)
            if n.null:
                best = j + 1
        return best

    def _find(self, text, start):
        for s in range(start, len(text) + 1):
            e = self._longest(text, s)
            if e is not None:
                return s, e
        return None

    def find(self, text: str):
        return self._find(text, 0)

    def findall(self, text: str):
        out, i, last = [], 0, None
        while i <= len(text):
            m = self._find(text, i)
            if m is None:
                break
            s, e = m
            if s == e:
                if s != last:
                    out.append(m)
                i = s + 1
            else:
                out.append(m)
                i = last = e
        return out
