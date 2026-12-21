import inspect
import re

import pytest
import wrap as wrap_mod
from wrap import wrap


@pytest.mark.parametrize("text, width, expected", [
    ("aaa bb cc\n\n  \nd", 6, ["aaa bb", "cc", "", "d"]),
    ("the quick brown fox", 10, ["the quick", "brown fox"]),
    ("the quick brown fox", 9, ["the quick", "brown fox"]),   # 딱 맞는 길이
    ("the quick brown fox", 8, ["the", "quick", "brown", "fox"]),
    ("a  b\t\tc\nd", 80, ["a b c d"]),                          # 공백·줄바꿈은 구분 하나
    ("abcdefghij", 4, ["abcd", "efgh", "ij"]),
    ("x abcdefghij y", 4, ["x", "abcd", "efgh", "ij y"]),       # 긴 단어는 새 줄, 마지막 조각은 이어짐
    ("abcdefgh z", 4, ["abcd", "efgh", "z"]),                   # 정확히 나누어떨어짐
    ("one\n\n\n\ntwo", 10, ["one", "", "two"]),                 # 빈 줄 여러 개 = 구분 하나
    ("\n\n  one  \n\n", 10, ["one"]),                           # 앞뒤 빈 줄 무시
    ("a\n \t \nb", 10, ["a", "", "b"]),                         # 공백만 있는 줄도 빈 줄
    ("a b", 1, ["a", "b"]),
    ("", 5, []),
    (" \n\t\n ", 5, []),
])
def test_wrap(text, width, expected):
    assert wrap(text, width) == expected


def test_lines_within_width():
    text = "lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor"
    for w in range(1, 30):
        for line in wrap(text, w):
            assert len(line) <= w and line == line.strip() and line


@pytest.mark.parametrize("w", [0, -3])
def test_invalid_width(w):
    with pytest.raises(ValueError):
        wrap("abc", w)


def test_no_textwrap():
    assert not re.search(r"\btextwrap\b", inspect.getsource(wrap_mod))
