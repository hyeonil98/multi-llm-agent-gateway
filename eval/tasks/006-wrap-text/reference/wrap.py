def _paragraphs(text: str) -> list[str]:
    paras, cur = [], []
    for line in text.split("\n"):
        if line.strip():
            cur.append(line)
        elif cur:
            paras.append(" ".join(cur))
            cur = []
    if cur:
        paras.append(" ".join(cur))
    return paras


def _fill(para: str, width: int) -> list[str]:
    lines, cur = [], ""
    for w in para.split():
        if len(w) > width:
            if cur:
                lines.append(cur)
            while len(w) > width:
                lines.append(w[:width])
                w = w[width:]
            cur = w
        elif not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= width:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def wrap(text: str, width: int) -> list[str]:
    if width < 1:
        raise ValueError("width must be >= 1")
    out: list[str] = []
    for i, p in enumerate(_paragraphs(text)):
        if i:
            out.append("")
        out.extend(_fill(p, width))
    return out
