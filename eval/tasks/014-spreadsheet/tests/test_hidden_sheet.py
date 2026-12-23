from fractions import Fraction

import pytest
from sheet import Err, Sheet

REF, DIV, VALUE, CYCLE, PARSE = (Err(c) for c in ("#REF!", "#DIV/0!", "#VALUE!", "#CYCLE!", "#PARSE!"))


def make(**cells):
    s = Sheet()
    for k, v in cells.items():
        s.set(k, v)
    return s


def calc(formula, **cells):
    s = make(**cells)
    s.set("Z99", formula)
    return s.get("Z99")


def test_plain_values():
    s = make(A1="12", A2="-0.5", A3="hi", A4=" 12", A5="1e3", A6=".5", A7="--1")
    assert s.get("A1") == 12 and isinstance(s.get("A1"), Fraction)
    assert s.get("A2") == Fraction(-1, 2)
    assert [s.get(f"A{i}") for i in range(3, 8)] == ["hi", " 12", "1e3", ".5", "--1"]
    assert s.get("B1") is None and s.raw("B1") == "" and s.raw("A4") == " 12"
    s.set("A1", "")
    assert s.get("A1") is None and s.raw("A1") == ""


@pytest.mark.parametrize("name", ["a1", "A0", "A01", "AAA1", "$A1", "1", "A", "", "A1 "])
def test_bad_cell_names(name):
    s = Sheet()
    for call in (lambda: s.get(name), lambda: s.raw(name), lambda: s.set(name, "1"),
                 lambda: s.copy(name, "A1"), lambda: s.copy("A1", name)):
        with pytest.raises(ValueError):
            call()


@pytest.mark.parametrize("f,want", [
    ("=1+2*3", 7), ("=(1+2)*3", 9), ("=10-4-3", 3), ("=24/4/2", 3), ("=1/3", Fraction(1, 3)),
    ("=-2*-3", 6), ("=--1", 1), ("=2--1", 3), ("=0.1+0.2=0.3", 1), ("=1+1>1", 1), ("=2<>2", 0),
    ("=(1<2)+(3>=3)", 2), ("= 1 + 2 ", 3), ('="A1"', "A1"), ('=""', ""),
    ("=1/0", DIV), ('="a"+1', VALUE), ('="a"="a"', VALUE), ('=-"a"', VALUE),
    ('="a"+1/0', DIV), ("=#REF!+1/0", REF), ("=1/0+#REF!", DIV), ('="a"/0', VALUE),
])
def test_expressions(f, want):
    assert calc(f) == want


@pytest.mark.parametrize("f", ["=", "=1+", "=1<2<3", "=(1", "=1)", "=a1", "=sum(1)", "=FOO(1)", "=SUM()", "=IF(1,2)",
                               "=IFERROR(1)", "=IF(1,2,3,4)", "=A1:A2", "=A1:A2+1", "=IF(A1:A2,1,2)", "=A01", "=A0",
                               "=1 2", '="a', "=SUM(A1 :A2)", "=+1", "=.5", "=SUM((A1:A2))", "=AAA1", "=A1&A2"])
def test_parse_errors(f):
    assert calc(f, A1="1") == PARSE


def test_references_and_empty_cells():
    assert calc("=A1+$B$2*2", A1="1", B2="3") == 7
    got = calc("=A1")
    assert got == 0 and isinstance(got, Fraction)
    assert calc("=A1", A1="x") == "x"
    assert calc("=A1=0") == 1
    assert calc("=IF(1,A1,2)") == 0
    assert calc("=AB12+1", AB12="4") == 5


def test_aggregates():
    cells = dict(A1="1", A2="x", A3="5", B1="-2", B3="=1+1")
    assert calc("=SUM(A1:B3)", **cells) == 6
    assert calc("=SUM(B3:A1)", **cells) == 6
    assert calc("=SUM(A3:B1)", **cells) == 6
    assert calc("=COUNT(A1:B3)", **cells) == 4
    assert calc("=MIN(A1:B3)", **cells) == -2
    assert calc("=MAX(A1:A3,7,B1)", **cells) == 7
    assert calc("=SUM(A2:A2)", **cells) == 0
    assert calc("=MIN(C1:C9)", **cells) == 0
    assert calc("=MAX(C1:C9,B1)", **cells) == -2
    assert calc("=SUM(A2)", **cells) == VALUE
    assert calc("=COUNT(A2)", **cells) == VALUE
    assert calc("=COUNT(C1)", **cells) == 1
    assert calc("=COUNT(C1:C1)", **cells) == 0
    assert calc('=SUM("a",1/0)', **cells) == DIV
    assert calc("=SUM(A1:A3)*2+COUNT(1,2)", **cells) == 14
    assert calc('=SUM(A1:A1,"1")', **cells) == VALUE


def test_first_error_in_range_is_row_major():
    assert calc("=SUM(A1:B2)", B1="=1/0", A2="=#REF!") == DIV
    assert calc("=COUNT(A1:B2)", B2="=1/0", A2="=#REF!") == REF
    assert calc("=SUM(B1:B2,A1:A2)", B2="=1/0", A1="=#REF!") == DIV


def test_if_and_iferror():
    assert calc("=IF(0,1/0,5)") == 5
    assert calc("=IF(2,5,1/0)") == 5
    assert calc("=IF(1/0,1,2)") == DIV
    assert calc('=IF("a",1,2)') == VALUE
    assert calc("=IF(A1,1,2)") == 2
    assert calc("=IFERROR(1/0,7)") == 7
    assert calc('=IFERROR("ok",1/0)') == "ok"
    assert calc("=IFERROR(1/0,#REF!)") == REF
    assert calc("=IFERROR(A1,3)", A1="=1+") == 3
    assert calc("=IFERROR(A1,3)") == 0


def test_cycles():
    s = make(A1="=B1+1", B1="=IFERROR(A1,5)", C1="=A1+1", D1="=IFERROR(A1,9)", E1="=E1", F1="=SUM(F1:F3)")
    assert s.get("D1") == 9  # 계산 순서와 상관없어야 한다
    assert s.get("A1") == s.get("B1") == s.get("C1") == s.get("E1") == s.get("F1") == CYCLE
    s = make(A1="=IF(1,5,B1)", B1="=A1")  # 고르지 않은 갈래도 의존 관계
    assert s.get("A1") == s.get("B1") == CYCLE
    s.set("B1", "3")
    assert s.get("A1") == 5
    # 순환 두 개를 잇는 셀은 순환이 아니다
    s = make(A1="=A2", A2="=A1", B1="=IFERROR(A1,1)+C1", C1="2", D1="=D2+B1", D2="=D1")
    assert s.get("B1") == 3 and s.get("D1") == CYCLE
    # 해석할 수 없는 수식에는 의존 관계가 없다
    s = make(A1="=B1+", B1="=A1")
    assert s.get("A1") == PARSE and s.get("B1") == PARSE


def test_recalculates_after_change():
    s = make(A1="1", B1="=A1*2", C1="=B1+A1")
    assert s.get("C1") == 3
    s.set("A1", "10")
    assert s.get("C1") == 30
    s.set("A1", "")
    assert s.get("C1") == 0


def test_long_chain():
    s = make(A1="1")
    for i in range(2, 3001):
        s.set(f"A{i}", f"=A{i - 1}+1")
    assert s.get("A3000") == 3000
    s.set("A1", "=A3000")
    assert s.get("A1500") == CYCLE


def test_copy_shifts_relative_parts():
    s = make(B2='=A1+$A1 + A$1*$A$1+SUM(A1:$C$3)&""')
    s.copy("B2", "C4")
    assert s.raw("C4") == s.raw("B2")  # 해석할 수 없는 수식은 그대로
    s = make(B2='=A1+$A1 + A$1*$A$1+SUM(A1:$C$3)+IFERROR("A1",1)')
    s.copy("B2", "C4")
    assert s.raw("C4") == '=B3+$A3 + B$1*$A$1+SUM(B3:$C$3)+IFERROR("A1",1)'
    s.copy("B2", "B1")
    assert s.raw("B1") == '=#REF!+#REF! + A$1*$A$1+SUM(#REF!)+IFERROR("A1",1)'
    assert s.raw("B2").startswith("=A1+$A1 ")


def test_copy_columns_and_plain_cells():
    s = make(B1="=Z1+AZ2+A1", C1="007", D1="=ZZ1+#REF!")
    s.copy("B1", "C1")
    assert s.raw("C1") == "=AA1+BA2+B1"
    s.copy("B1", "A1")
    assert s.raw("A1") == "=Y1+AY2+#REF!"
    s.copy("D1", "E5")
    assert s.raw("E5") == "=#REF!+#REF!" and s.get("E5") == REF
    s = make(A1="A1", B1="x")
    s.copy("A1", "B2")
    assert s.raw("B2") == "A1"
    s.copy("C9", "B1")
    assert s.raw("B1") == "" and s.get("B1") is None


def test_insert_rows():
    s = make(A1="=SUM(A3:A5)+$A$4+A2", A2="1", A3="2", A4="3", A5='=IF(A4,A3,"A4")', B4="=B4+")
    s.insert_rows(4, 2)
    assert s.raw("A1") == "=SUM(A3:A7)+$A$6+A2"
    assert s.raw("A7") == '=IF(A6,A3,"A4")' and s.raw("A4") == s.raw("A5") == ""
    assert s.raw("B6") == "=B4+"
    assert s.get("A1") == 2 + 3 + 2 + 3 + 1
    s.insert_rows(1, 1)
    assert s.raw("A2") == "=SUM(A4:A8)+$A$7+A3" and s.raw("A1") == ""
    s = make(A1="=SUM(A3:A5)")
    s.insert_rows(6, 1)
    assert s.raw("A1") == "=SUM(A3:A5)"
    s.insert_rows(3, 1)
    assert s.raw("A1") == "=SUM(A4:A6)"


def test_delete_rows():
    s = make(A1="=SUM(B2:B5)*$B$7", B2="1", B3="2", B4="3", B5="4", B7="10")
    s.delete_rows(4, 2)
    assert s.raw("A1") == "=SUM(B2:B3)*$B$5" and s.get("A1") == 30
    assert s.raw("B5") == "10" and s.raw("B7") == ""
    s.delete_rows(5, 1)
    assert s.raw("A1") == "=SUM(B2:B3)*#REF!" and s.get("A1") == REF


@pytest.mark.parametrize("rng,at,n,want", [
    ("B3:B6", 1, 2, "B1:B4"), ("B3:B6", 2, 2, "B2:B4"), ("B3:B6", 4, 2, "B3:B4"), ("B3:B6", 5, 5, "B3:B4"),
    ("B3:B6", 3, 4, "#REF!"), ("B3:B6", 2, 9, "#REF!"), ("B3:B6", 7, 3, "B3:B6"), ("B$3:$C6", 3, 1, "B$3:$C5"),
    ("C6:B3", 2, 2, "C4:B2"), ("C6:B3", 5, 3, "C4:B3"), ("B3:C3", 3, 1, "#REF!"), ("B3:C3", 4, 1, "B3:C3"),
])
def test_delete_rows_shrinks_ranges(rng, at, n, want):
    s = Sheet()
    s.set("A20", f"=SUM( {rng} )")
    s.delete_rows(at, n)
    assert s.raw(f"A{20 - n}") == f"=SUM( {want} )"


def test_row_arguments():
    s = make(A1="1")
    for at, n in ((0, 1), (1, 0), (-1, 1), (1, -1)):
        with pytest.raises(ValueError):
            s.insert_rows(at, n)
        with pytest.raises(ValueError):
            s.delete_rows(at, n)
    assert s.get("A1") == 1
