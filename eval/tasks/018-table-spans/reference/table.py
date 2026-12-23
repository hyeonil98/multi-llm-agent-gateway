import unicodedata
from dataclasses import dataclass

# (위, 아래, 왼쪽, 오른쪽)
JOINTS = {
    (0, 0, 1, 1): "─", (1, 1, 0, 0): "│",
    (0, 1, 0, 1): "┌", (0, 1, 1, 0): "┐", (1, 0, 0, 1): "└", (1, 0, 1, 0): "┘",
    (1, 1, 0, 1): "├", (1, 1, 1, 0): "┤", (0, 1, 1, 1): "┬", (1, 0, 1, 1): "┴", (1, 1, 1, 1): "┼",
}


@dataclass
class Cell:
    text: str
    colspan: int = 1
    rowspan: int = 1
    align: str = "left"


@dataclass(eq=False)
class _Box:
    row: int
    col: int
    cell: Cell

    def __post_init__(self):
        self.lines = self.cell.text.split("\n")
        self.width = max(map(display_width, self.lines))


def display_width(text: str) -> int:
    return sum(0 if unicodedata.category(c) in ("Mn", "Me")
               else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def _place(rows):
    grid, boxes = {}, []
    for r, row in enumerate(rows):
        c = 0
        for item in row:
            cell = Cell(item) if isinstance(item, str) else item
            if cell.colspan < 1 or cell.rowspan < 1:
                raise ValueError("span must be >= 1")
            if cell.align not in ("left", "right", "center"):
                raise ValueError(f"bad align: {cell.align!r}")
            if r + cell.rowspan > len(rows):
                raise ValueError("rowspan goes past the last row")
            while (r, c) in grid:
                c += 1
            box = _Box(r, c, cell)
            boxes.append(box)
            for rr in range(r, r + cell.rowspan):
                for cc in range(c, c + cell.colspan):
                    if (rr, cc) in grid:
                        raise ValueError("cells overlap")
                    grid[rr, cc] = box
    ncols = max((c for _, c in grid), default=-1) + 1
    if not ncols or len(grid) != ncols * len(rows):
        raise ValueError("table has holes")
    return grid, boxes, ncols


def _sizes(boxes, nrows, ncols):
    widths, heights = [0] * ncols, [0] * nrows
    for b in boxes:
        if b.cell.colspan == 1:
            widths[b.col] = max(widths[b.col], b.width)
        if b.cell.rowspan == 1:
            heights[b.row] = max(heights[b.row], len(b.lines))
    heights = [h or 1 for h in heights]
    for b in sorted(boxes, key=lambda b: (b.cell.colspan, b.row, b.col)):
        n = b.cell.colspan
        lack = b.width - sum(widths[b.col:b.col + n]) - 3 * (n - 1)
        if n > 1 and lack > 0:
            for i in range(n):
                widths[b.col + i] += lack // n + (i < lack % n)
    for b in sorted(boxes, key=lambda b: (b.cell.rowspan, b.row, b.col)):
        n = b.cell.rowspan
        lack = len(b.lines) - sum(heights[b.row:b.row + n]) - (n - 1)
        if n > 1 and lack > 0:
            heights[b.row + n - 1] += lack
    return widths, heights


def _content(box, line, width):
    text = box.lines[line] if line < len(box.lines) else ""
    space = width - display_width(text)
    left = {"left": 0, "right": space, "center": space // 2}[box.cell.align]
    return " " * (left + 1) + text + " " * (space - left + 1)


def render(rows) -> str:
    if not rows:
        return ""
    grid, boxes, ncols = _place(rows)
    nrows = len(rows)
    widths, heights = _sizes(boxes, nrows, ncols)
    tops = [0]  # 행마다 첫 줄 번호 (가로선 포함)
    for h in heights:
        tops.append(tops[-1] + h + 1)

    def at(r, c):
        return grid.get((r, c))

    def text_of(box, y):
        n = box.cell.colspan
        return _content(box, y - tops[box.row], sum(widths[box.col:box.col + n]) + 3 * (n - 1))

    out = []
    for r in range(nrows + 1):
        # 가로선
        line, c = [], 0
        while c <= ncols:
            up, down = at(r - 1, c - 1) is not at(r - 1, c), at(r, c - 1) is not at(r, c)
            left, right = at(r - 1, c - 1) is not at(r, c - 1), at(r - 1, c) is not at(r, c)
            line.append(JOINTS[up, down, left, right])
            if c == ncols:
                break
            if right:
                line.append("─" * (widths[c] + 2))
                c += 1
            else:
                box = at(r, c)
                line.append(text_of(box, tops[r] - 1))
                c += box.cell.colspan
        out.append("".join(line))
        if r == nrows:
            return "\n".join(out)
        # 내용
        for y in range(tops[r], tops[r] + heights[r]):
            line, c = ["│"], 0
            while c < ncols:
                box = at(r, c)
                line += [text_of(box, y), "│"]
                c += box.cell.colspan
            out.append("".join(line))
