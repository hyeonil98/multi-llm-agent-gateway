"""템플릿을 토큰으로 나눈다. 토큰: (kind, value, line). kind 는 "text", "var", "tag".

`{{ ... }}`, `{% ... %}` 는 한 줄 안에서 닫혀야 한다.
태그 하나만 있는 줄(앞뒤 공백·탭만 허용)은 줄 전체(줄바꿈 포함)를 출력하지 않는다.
"""

import re

from tmpl.errors import TemplateError

STANDALONE = re.compile(r"[ \t]*\{%((?:(?!%\}).)*)%\}[ \t]*(?:\r\n|\n|\r)?")
CLOSE = {"{{": ("}}", "var"), "{%": ("%}", "tag")}


def tokenize(template: str) -> list[tuple[str, str, int]]:
    tokens: list[tuple[str, str, int]] = []
    for ln, line in enumerate(template.splitlines(keepends=True), 1):
        m = STANDALONE.fullmatch(line)
        if m:
            tokens.append(("tag", m.group(1).strip(), ln))
            continue
        i = 0
        while i < len(line):
            starts = [p for p in (line.find("{{", i), line.find("{%", i)) if p >= 0]
            if not starts:
                tokens.append(("text", line[i:], ln))
                break
            j = min(starts)
            if j > i:
                tokens.append(("text", line[i:j], ln))
            close, kind = CLOSE[line[j:j + 2]]
            k = line.find(close, j + 2)
            if k < 0:
                raise TemplateError(f"unclosed '{line[j:j + 2]}'", ln)
            tokens.append((kind, line[j + 2:k].strip(), ln))
            i = k + 2
    return tokens
