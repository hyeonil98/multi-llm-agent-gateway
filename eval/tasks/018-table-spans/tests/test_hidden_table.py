import pytest
from table import Cell, display_width, render


def check(rows, want):
    assert render(rows) == want.strip("\n")


def test_empty_text():
    check([[""]], """
┌──┐
│  │
└──┘
""")


def test_plain_grid_and_alignment():
    rows = [["id", "name"], [Cell("7", align="right"), Cell("abc", align="center")],
            ["100", Cell("x\nyyy", align="center")]]
    check(rows, """
┌─────┬──────┐
│ id  │ name │
├─────┼──────┤
│   7 │ abc  │
├─────┼──────┤
│ 100 │  x   │
│     │ yyy  │
└─────┴──────┘
""")


def test_rowspan_example():
    check([[Cell("a", rowspan=2), "bb"], ["c"]], """
┌───┬────┐
│ a │ bb │
│   ├────┤
│   │ c  │
└───┴────┘
""")


def test_colspan_junctions():
    # 모자란 1칸은 왼쪽 열(b)에
    check([[Cell("top", 2), "r"], ["a", "b", "c"], ["d", Cell("bottom", 2)]], """
┌────────┬───┐
│ top    │ r │
├───┬────┼───┤
│ a │ b  │ c │
├───┼────┴───┤
│ d │ bottom │
└───┴────────┘
""")


def test_pinwheel():
    check([[Cell("1", 2), Cell("2", 1, 2)], [Cell("3", 1, 2), "4"], [Cell("5", 2)]], """
┌───────┬───┐
│ 1     │ 2 │
├───┬───┤   │
│ 3 │ 4 │   │
│   ├───┴───┤
│   │ 5     │
└───┴───────┘
""")


def test_text_on_the_rule_line():
    check([[Cell("l1\nl2\nl3\nl4", 1, 2), "x"], ["y"]], """
┌────┬───┐
│ l1 │ x │
│ l2 ├───┤
│ l3 │ y │
│ l4 │   │
└────┴───┘
""")


def test_block_right_aligned():
    check([[Cell("ab\ncd\nef", 2, 2, "right"), "x"], ["y"], ["p", "q", "r"]], """
┌───────┬───┐
│    ab │ x │
│    cd ├───┤
│    ef │ y │
├───┬───┼───┤
│ p │ q │ r │
└───┴───┴───┘
""")


def test_width_remainder_goes_left():
    check([[Cell("abcdefghijk", 3)], ["a", "b", "c"]], """
┌─────────────┐
│ abcdefghijk │
├────┬────┬───┤
│ a  │ b  │ c │
└────┴────┴───┘
""")


def test_smaller_colspan_first():
    # 넓은 셀이 위에 있어도 colspan 이 작은 것부터
    check([[Cell("wwwwwwwwwwww", 3)], [Cell("vvvvvvv", 2), "c"], ["a", "b", "c"]], """
┌──────────────┐
│ wwwwwwwwwwww │
├──────────┬───┤
│ vvvvvvv  │ c │
├─────┬────┼───┤
│ a   │ b  │ c │
└─────┴────┴───┘
""")


def test_column_without_single_cells():
    check([[Cell("hello", 2)]], """
┌───────┐
│ hello │
└───────┘
""")


def test_rows_without_single_cells():
    # 모자란 줄은 마지막 행에
    check([[Cell("a", 1, 2), Cell("b\nc\nd\ne", 1, 2)], []], """
┌───┬───┐
│ a │ b │
│   │ c │
│   │ d │
│   │ e │
└───┴───┘
""")


def test_wide_and_combining():
    check([["이름", "x"], [Cell("a", align="right"), Cell("값", align="center")], ["e\u0301", "ab c"]], """
┌──────┬──────┐
│ 이름 │ x    │
├──────┼──────┤
│    a │  값  │
├──────┼──────┤
│ e\u0301    │ ab c │
└──────┴──────┘
""")


def test_two_tall_cells():
    check([[Cell("a", 1, 3), "1", Cell("b", 1, 3)], ["2"], ["3"]], """
┌───┬───┬───┐
│ a │ 1 │ b │
│   ├───┤   │
│   │ 2 │   │
│   ├───┤   │
│   │ 3 │   │
└───┴───┴───┘
""")


def test_horizontal_line_without_joint():
    check([[Cell("a", 2)], [Cell("b", 2)]], """
┌─────┐
│ a   │
├─────┤
│ b   │
└─────┘
""")


def test_rowspan_in_the_middle():
    check([["a", Cell("b", 1, 2), "c"], ["d", "e"]], """
┌───┬───┬───┐
│ a │ b │ c │
├───┤   ├───┤
│ d │   │ e │
└───┴───┴───┘
""")


def test_no_rows():
    assert render([]) == ""


def test_height_shortage_goes_to_last_row():
    lines = render([[Cell("1\n2\n3\n4\n5\n6", 1, 2), "x"], ["y"]]).split("\n")
    assert lines[2] == "│ 2 ├───┤" and lines[3] == "│ 3 │ y │" and len(lines) == 8


def test_display_width():
    assert display_width("") == 0
    assert display_width("ab c") == 4
    assert display_width("한a글") == 5
    assert display_width("\uff21") == 2      # 전각 A
    assert display_width("e\u0301") == 1     # 결합 문자
    assert display_width("a\u20dd") == 1     # Me
    assert display_width("\u304b\u3099") == 2  # 폭은 W 지만 결합 문자


@pytest.mark.parametrize("rows", [
    [["a", "b"], ["c"]],                                             # 빈칸
    [["a"], ["b", "c"]],
    [[Cell("a", rowspan=2)]],                                        # 아래로 나감
    [["a", Cell("b", rowspan=2), "c"], [Cell("d", colspan=2), "e"]],  # 겹침
    [["a"], []],
    [[Cell("a", colspan=0)]], [[Cell("a", rowspan=0)]], [[Cell("a", align="top")]],
])
def test_errors(rows):
    with pytest.raises(ValueError):
        render(rows)
