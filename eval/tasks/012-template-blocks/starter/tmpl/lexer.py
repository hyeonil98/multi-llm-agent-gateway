"""템플릿을 토큰으로 나눈다. 토큰: (kind, value, line). kind 는 "text" 또는 "var".

`{{ ... }}` 는 한 줄 안에서 닫혀야 한다.
"""

from tmpl.errors import TemplateError


def tokenize(template: str) -> list[tuple[str, str, int]]:
    tokens: list[tuple[str, str, int]] = []
    for ln, line in enumerate(template.splitlines(keepends=True), 1):
        i = 0
        while i < len(line):
            j = line.find("{{", i)
            if j < 0:
                tokens.append(("text", line[i:], ln))
                break
            if j > i:
                tokens.append(("text", line[i:j], ln))
            k = line.find("}}", j + 2)
            if k < 0:
                raise TemplateError("unclosed '{{'", ln)
            tokens.append(("var", line[j + 2:k].strip(), ln))
            i = k + 2
    return tokens
