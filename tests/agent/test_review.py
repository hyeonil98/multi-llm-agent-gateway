"""리뷰 출력 파싱: 코드 블록/앞뒤 설명 허용, 모르는 분류는 other, 형식 깨짐은 에러."""

import pytest

from coding_agent.review import ReviewParseError, parse_review


def test_plain_json():
    r = parse_review('{"verdict": "pass", "issues": []}')
    assert r.verdict == "pass" and r.issues == []


def test_fenced_json_with_text_around():
    text = """검토 결과입니다.
```json
{"verdict": "fix", "summary": "s", "issues": [
  {"severity": "high", "category": "bug", "file": "a.py", "line": 3, "message": "off by one"},
  {"severity": "weird", "category": "naming", "message": "x"}
]}
```
끝."""
    r = parse_review(text)
    assert r.verdict == "fix"
    assert r.issues[0].render() == "[high/bug] a.py:3 off by one"
    assert r.issues[1].category == "other" and r.issues[1].severity == "medium"


def test_low_only_is_not_blocking():
    r = parse_review('{"verdict": "fix", "issues": [{"severity": "low", "message": "nit"}]}')
    assert r.blocking == []


@pytest.mark.parametrize("text", ["no json here", '{"verdict": "maybe"}', "{broken"])
def test_invalid(text):
    with pytest.raises(ReviewParseError):
        parse_review(text)
