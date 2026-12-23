class ConfigError(ValueError):
    def __init__(self, msg: str, line: int | None = None):
        super().__init__(f"line {line}: {msg}" if line is not None else msg)
        self.line = line


def parse(text: str) -> dict[str, dict[str, str]]:
    raw: dict[str, dict[str, list]] = {}  # section -> key -> [value, line]
    cur = None
    last = None  # [value, line] 이어 붙일 대상
    for i, line in enumerate(text.split("\n"), 1):
        line = line.rstrip("\r")
        s = line.strip()
        if not s:
            last = None
            continue
        if s[0] in "#;":
            continue
        if line[0] in " \t":
            if last is None:
                raise ConfigError("continuation line without a key", i)
            last[0] += "\n" + s
            continue
        if s.startswith("["):
            name = s[1:-1].strip() if s.endswith("]") else ""
            if not name:
                raise ConfigError("bad section header", i)
            cur = name
            raw.setdefault(name, {})
            last = None
            continue
        seps = [p for p in (line.find("="), line.find(":")) if p >= 0]
        if not seps:
            raise ConfigError("expected key = value", i)
        if cur is None:
            raise ConfigError("key before any section", i)
        p = min(seps)
        key, value = line[:p].strip().lower(), line[p + 1:].strip()
        if not key:
            raise ConfigError("empty key", i)
        if key in raw[cur]:
            raise ConfigError(f"duplicate key {key!r}", i)
        last = raw[cur][key] = [value, i]

    defaults = raw.get("DEFAULT", {})

    def lookup(sec, key):
        if key in raw[sec]:
            return raw[sec][key]
        return defaults.get(key)

    def resolve(sec, key, stack):
        value, line = lookup(sec, key)
        if (sec, key) in stack:
            raise ConfigError(f"interpolation cycle at {sec}:{key}", line)
        stack = stack | {(sec, key)}
        out, i = [], 0
        while i < len(value):
            c = value[i]
            if c != "$":
                out.append(c)
                i += 1
                continue
            nxt = value[i + 1:i + 2]
            if nxt == "$":
                out.append("$")
                i += 2
                continue
            if nxt != "{":
                raise ConfigError("bad '$'", line)
            j = value.find("}", i + 2)
            if j < 0:
                raise ConfigError("unclosed '${'", line)
            ref = value[i + 2:j]
            rs, colon, rk = ref.partition(":")
            if not colon:
                rs, rk = sec, ref
            rk = rk.strip().lower()
            if rs not in raw or not rk or lookup(rs, rk) is None:
                raise ConfigError(f"bad reference ${{{ref}}}", line)
            out.append(resolve(rs, rk, stack))
            i = j + 1
        return "".join(out)

    result: dict[str, dict[str, str]] = {}
    for sec, keys in raw.items():
        names = list(keys) + ([k for k in defaults if k not in keys] if sec != "DEFAULT" else [])
        result[sec] = {k: resolve(sec, k, frozenset()) for k in names}
    return result
