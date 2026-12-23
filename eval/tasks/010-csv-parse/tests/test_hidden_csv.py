import pytest
from csvparse import CsvError, parse_csv


def line_of(text, **kw):
    with pytest.raises(CsvError) as e:
        parse_csv(text, **kw)
    assert isinstance(e.value, ValueError)
    return e.value.line


@pytest.mark.parametrize("text,want", [
    ("", []),
    ("a", [["a"]]),
    ("a\n", [["a"]]),
    ("a\r\n", [["a"]]),
    ("a,b\nc,d", [["a", "b"], ["c", "d"]]),
    ("a,b\r\nc,d\r\n", [["a", "b"], ["c", "d"]]),
    ("a\rb\rc", [["a"], ["b"], ["c"]]),
    ("a\r\n\r\nb", [["a"], [""], ["b"]]),
    ("a\n\nb", [["a"], [""], ["b"]]),
    ("\n", [[""]]),
    ("\n\n", [[""], [""]]),
    ("a,", [["a", ""]]),
    (",", [["", ""]]),
    ("a,,b", [["a", "", "b"]]),
    (" a , b ", [[" a ", " b "]]),
    ('a"b,c', [['a"b', "c"]]),
    (' "x",y', [[' "x"', "y"]]),
])
def test_basic(text, want):
    assert parse_csv(text) == want


def test_quoted_fields():
    assert parse_csv('"a,b","c""d"""') == [["a,b", 'c"d"']]
    assert parse_csv('""') == [[""]]
    assert parse_csv('"",""\n') == [["", ""]]
    assert parse_csv('""""') == [['"']]


def test_newlines_inside_quotes_kept_verbatim():
    assert parse_csv('"a\nb","c\r\nd","e\rf"') == [["a\nb", "c\r\nd", "e\rf"]]


def test_example():
    assert parse_csv('id,memo\n1,"a ""b""\nc"\n') == [["id", "memo"], ["1", 'a "b"\nc']]


def test_other_delimiters():
    assert parse_csv('a;"b;c";d', delimiter=";") == [["a", "b;c", "d"]]
    assert parse_csv("a\tb,c", delimiter="\t") == [["a", "b,c"]]


@pytest.mark.parametrize("bad", ["", ",,", '"', "\n", "\r", 1, None])
def test_bad_delimiter(bad):
    with pytest.raises(ValueError):
        parse_csv("a", delimiter=bad)


def test_unterminated_quote_reports_opening_line():
    assert line_of('a\nb,"c\nd\ne') == 2
    assert line_of('"') == 1
    assert line_of('x\r\ny\r\n"abc') == 3


def test_garbage_after_closing_quote():
    assert line_of('"a"b') == 1
    assert line_of('ok\n"multi\nline"x,y') == 3
    assert line_of('"a" ,b') == 1
    assert line_of('"a\r\nb"c') == 2


def test_strict_columns_uses_record_start_line():
    assert parse_csv("a,b\n1,2\n", strict_columns=True) == [["a", "b"], ["1", "2"]]
    assert line_of('a,b\n"x\ny",z\n1\n', strict_columns=True) == 4
    assert line_of('a,b\n"x\ny"\n', strict_columns=True) == 2
    assert line_of("a,b\n\n", strict_columns=True) == 2
    # strict 가 아니면 필드 수가 달라도 됨
    assert parse_csv("a,b\n1\n") == [["a", "b"], ["1"]]


def test_line_counting_with_mixed_newlines():
    assert line_of('a\rb\r\nc\n"d', ) == 4
