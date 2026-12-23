import itertools

import pytest
from rx import Rx, RxError


def lang(p, alphabet="ab", upto=3):
    rx = Rx(p)
    words = ("".join(w) for n in range(upto + 1) for w in itertools.product(alphabet, repeat=n))
    return {w for w in words if rx.fullmatch(w)}


ALL = lang("[ab]*")


def test_basic_operators():
    assert len(ALL) == 15
    assert lang("a|ab") == {"a", "ab"}
    assert lang("(ab|a)b?") == {"a", "ab", "abb"}
    assert lang("a+") == {"a", "aa", "aaa"}
    assert lang("a{2}") == {"aa"}
    assert lang("a{2,}") == {"aa", "aaa"}
    assert lang("(a|b){1,2}") == {"a", "b", "aa", "ab", "ba", "bb"}
    assert lang("a{0}") == {""}
    assert lang("(ab){0,1}") == {"", "ab"}


@pytest.mark.parametrize("p,want", [("", {""}), ("()", {""}), ("a|", {"", "a"}), ("|a", {"", "a"}),
                                    ("&a", set()), ("&a*", {""}), ("(|a)b", {"b", "ab"}), ("()*", {""})])
def test_empty_pattern_and_branches(p, want):
    assert lang(p) == want


def test_intersection():
    assert lang(".*a&b.*") == {"ba", "baa", "bba"}
    assert lang("a&b|a") == {"a"}
    assert lang("a|a&b") == {"a"}
    assert lang("(a|b)&(b|c)") == {"b"}
    assert lang("..&~(aa)&~(bb)") == {"ab", "ba"}


def test_negation_precedence():
    assert lang("~a") == ALL - {"a"}
    assert lang("~a*") == ALL - {"", "a", "aa", "aaa"}
    assert lang("(~a)*") == ALL - {"a"}
    # (~a)b: b 로 끝나고, 그 앞이 "a" 하나가 아닌 것
    assert lang("~ab") == {w for w in ALL if w.endswith("b") and w[:-1] != "a"}
    assert lang("~(ab)") == ALL - {"ab"}
    assert lang("~~a") == {"a"}
    assert lang("~~~a") == ALL - {"a"}
    assert lang("a~b") == {w for w in ALL if w.startswith("a") and w[1:] != "b"}
    assert lang("~()") == ALL - {""}
    assert lang("~(.*aa.*)") == {w for w in ALL if "aa" not in w}
    assert lang("~a|a") == ALL
    assert lang("~a&a") == set()


def test_characters():
    assert Rx(".").fullmatch("\n") and Rx("[^a]").fullmatch("\n")
    assert Rx(r"\d+").fullmatch("0129") and not Rx(r"\d").fullmatch("\u0663")
    assert Rx(r"\w+").fullmatch("aZ_9") and not Rx(r"\w").fullmatch("\u00e9")
    assert not Rx(r"\w").fullmatch("-")
    assert Rx(r"\n").fullmatch("\n")
    assert Rx(r"\*\~\&\\\ ").fullmatch("*~&\\ ")
    assert Rx("a]}").fullmatch("a]}")
    assert Rx("\\\u00e9").fullmatch("\u00e9")
    assert Rx("한글|영어").fullmatch("영어")


def test_classes():
    one = lambda p: {c for c in "abcxyz-^]\\.*~&|(3 " if Rx(p).fullmatch(c)}  # noqa: E731
    assert one("[a-c]") == set("abc")
    assert one("[-a]") == set("-a")
    assert one("[a-]") == set("-a")
    assert one("[^-a]") == set("bcxyz^]\\.*~&|(3 ")
    assert one("[a^]") == set("a^")
    assert one(r"[\]\\]") == set("]\\")
    assert one("[.*~&|(]") == set(".*~&|(")
    assert one(r"[\dx-z]") == set("3xyz")
    assert one("[]") == set()
    assert one("[^]") == set("abcxyz-^]\\.*~&|(3 ")
    assert one(r"[\^-a]") == set("^a")
    assert one(r"[ -\-]") == set(" (*-&")


def test_empty_class_in_context():
    assert lang("[]*") == {""}
    assert lang("a[]|b") == {"b"}
    assert lang("[^]{2}") == {"aa", "ab", "ba", "bb"}
    assert lang("~[]") == ALL


@pytest.mark.parametrize("p,pos", [
    ("a(b", 1), ("(a(b", 2), ("(a(b)", 0), ("a)", 1), ("(a))b", 3),
    ("x[ab", 1), ("[", 0), ("[^", 0), ("[a-", 0), ("ab\\", 2), (r"a\q", 1), (r"\1", 0), (r"[a\s]", 2),
    ("[xc-a]", 2), (r"[\d-z]", 1), (r"[a-\w]", 1), (r"[x\]-A]", 2),
    ("*a", 0), ("a(+)", 2), ("a|?", 2), ("a&*", 2), ("~*", 1), ("{2}", 0),
    ("a**", 2), ("a+?", 2), ("a{2}?", 4), ("a{2}{3}", 4),
    ("a{", 1), ("a{}", 1), ("a{,3}", 1), ("a{x}", 1), ("a{3,2}", 1), ("a{101}", 1), ("a{1,101}", 1),
    ("a{1,2,3}", 1), ("a{ 1}", 1), ("a{-1}", 1), ("a{\u0663}", 1),
    ("~", 0), ("a~", 1), ("~|a", 0), ("(~)", 1), ("a&~&b", 2), ("~~", 1),
])
def test_errors(p, pos):
    with pytest.raises(RxError) as e:
        Rx(p)
    assert isinstance(e.value, ValueError)
    assert e.value.pos == pos


def test_find_is_leftmost_longest():
    assert Rx("a|ab").find("xab") == (1, 3)
    assert Rx("(a|ab)(c|bcd)?").find("abcd") == (0, 4)
    assert Rx("b+|a").find("cabbb") == (1, 2)
    assert Rx("a*").find("baa") == (0, 0)
    assert Rx("a").find("bbb") is None
    assert Rx("a").find("") is None
    assert Rx("").find("") == (0, 0)
    assert Rx("~a").find("a") == (0, 0)
    assert Rx("~(.*b.*)&.+").find("bbaacb") == (2, 5)
    # 중간에 맞지 않는 길이를 지나 더 긴 매치로 이어진다
    assert Rx("a(bbbc)?").find("abbbc") == (0, 5)
    assert Rx("a(bbbc)?").find("abbbd") == (0, 1)


def test_findall():
    assert Rx("a*").findall("aab") == [(0, 2), (3, 3)]
    assert Rx("a*").findall("baac") == [(0, 0), (1, 3), (4, 4)]
    assert Rx("a*").findall("") == [(0, 0)]
    assert Rx("").findall("ab") == [(0, 0), (1, 1), (2, 2)]
    assert Rx("aa").findall("aaaaa") == [(0, 2), (2, 4)]
    assert Rx("a|b*").findall("abba") == [(0, 1), (1, 3), (3, 4)]
    assert Rx(r"\d+&~(0.*)").findall("007 10 0 42") == [(2, 3), (4, 6), (9, 11)]
    assert Rx("x").findall("abc") == []


def test_no_exponential_blowup():
    assert not Rx("(a*)*b").fullmatch("a" * 20000)
    assert Rx("(a|a)*").fullmatch("a" * 20000)
    assert Rx("(a?){50}a{50}").fullmatch("a" * 50)
    assert Rx("(a?){50}a{50}").fullmatch("a" * 100)
    assert not Rx("(a?){50}a{50}").fullmatch("a" * 101)
    assert Rx("~(.*aa.*)&(a|b)*").fullmatch("ab" * 10000)
    assert Rx("((a*)*b)*c").find("a" * 1000) is None
    assert Rx("(.*)(.*)(.*)x").find("a" * 1000) is None
