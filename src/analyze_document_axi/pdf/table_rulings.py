"""Tables drawn as a grid of lines (rules R1 to R7 of the change add-table-rulings).

`find_ruled` turns the straight lines of a page (`Rule`s) and its fragments into tables: rows and
columns are the bands between neighbouring lines, a cell holds the fragments whose centre lies in
it, so wrapped text and vertically centred labels stay one cell. It runs after the text-layer rule
and only adds tables: fragments that already belong to a table are never used. Pure geometry and
text: no PDF library, no model.
"""

from collections.abc import Sequence, Set
from dataclasses import dataclass, field

from analyze_document_axi.pdf.reader import Rule
from analyze_document_axi.pdf.table_emit import Found, emit
from analyze_document_axi.pdf.table_grid import MAX_HEADER_ROWS, is_number, numeric_column
from analyze_document_axi.pdf.table_rows import Cell, Piece, Row, cell_text

SNAP = 2.0  # pt: lines this close are one line, and a line end this close to a line touches it
WALL_COVER = 0.5  # share of a cell's side that lines must cover to separate two cells
MIN_RULED_ROWS = 2
MIN_RULED_COLS = 2
MIN_WRAPPED_ROWS = 3  # a grid with a cell of several text lines needs this many rows with text
MIN_FILLED_SHARE = 0.5  # of the grid's cells hold text
MAX_CROSSING_SHARE = 0.05  # of the grid's fragments may lie across a wall between two cells
LINE_STEP = 0.5  # of the smaller height: centres farther apart are two text lines of a cell

Slot = tuple[int, int]  # (row band, column band)


@dataclass(frozen=True)
class _Seg:
    pos: float  # y of a horizontal segment, x of a vertical one
    lo: float
    hi: float


# ---- R1 segments, R2 grids -------------------------------------------------------------------


def _segments(items: Sequence[tuple[float, float, float]]) -> list[_Seg]:
    """R1: rules of one line (positions within SNAP) whose ranges touch become one segment."""
    lines: list[list[tuple[float, float, float]]] = []
    first = 0.0
    for item in sorted(items):
        if lines and item[0] - first <= SNAP:
            lines[-1].append(item)
        else:
            lines.append([item])
            first = item[0]
    out: list[_Seg] = []
    for line in lines:
        pos = round(sum(i[0] for i in line) / len(line), 1)
        spans: list[list[float]] = []
        for _, lo, hi in sorted(line, key=lambda i: (i[1], i[2])):
            if spans and lo - spans[-1][1] <= SNAP:
                spans[-1][1] = max(spans[-1][1], hi)
            else:
                spans.append([lo, hi])
        out.extend(_Seg(pos, lo, hi) for lo, hi in spans)
    return out


def _touch(h: _Seg, v: _Seg) -> bool:
    return h.lo - SNAP <= v.pos <= h.hi + SNAP and v.lo - SNAP <= h.pos <= v.hi + SNAP


def _grids(hs: Sequence[_Seg], vs: Sequence[_Seg]) -> list[tuple[list[_Seg], list[_Seg]]]:
    """R2: sets of touching segments that hold both directions, in reading order."""
    parent = list(range(len(hs) + len(vs)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, h in enumerate(hs):
        for j, v in enumerate(vs):
            if _touch(h, v):
                parent[find(i)] = find(len(hs) + j)
    groups: dict[int, tuple[list[_Seg], list[_Seg]]] = {}
    for i, h in enumerate(hs):
        groups.setdefault(find(i), ([], []))[0].append(h)
    for j, v in enumerate(vs):
        groups.setdefault(find(len(hs) + j), ([], []))[1].append(v)
    grids = [g for g in groups.values() if g[0] and g[1]]
    return sorted(grids, key=lambda g: (min(s.pos for s in g[0]), min(s.pos for s in g[1])))


# ---- R3 bands, R4 cells ----------------------------------------------------------------------


def _bands(values: Sequence[float]) -> list[float]:
    """Sorted line positions; a value within SNAP of the one kept before it is dropped."""
    out: list[float] = []
    for value in sorted(values):
        if not out or value - out[-1] > SNAP:
            out.append(value)
    return out


def _wall(segs: Sequence[_Seg], pos: float, lo: float, hi: float) -> bool:
    """A line at `pos` separates two cells when it covers enough of their shared side `lo..hi`."""
    cover = sum(max(0.0, min(s.hi, hi) - max(s.lo, lo)) for s in segs if abs(s.pos - pos) <= SNAP)
    return cover >= WALL_COVER * (hi - lo)


@dataclass
class _Grid:
    hs: list[_Seg]
    vs: list[_Seg]
    xs: list[float]  # vertical line positions
    ys: list[float]  # horizontal line positions and the ends of the vertical lines
    owners: dict[Slot, Slot] = field(default_factory=dict[Slot, Slot])

    def vwall(self, k: int, r: int) -> bool:
        """A vertical line at `xs[k]` over row band `r`."""
        return _wall(self.vs, self.xs[k], self.ys[r], self.ys[r + 1])

    def owner(self, r: int, c: int) -> Slot:
        """The slot whose cell covers slot `(r, c)`: spans reach right first, then down."""
        if (r, c) not in self.owners:
            if c > 0 and not self.vwall(c, r):
                self.owners[r, c] = self.owner(r, c - 1)
            elif r > 0 and not _wall(self.hs, self.ys[r], self.xs[c], self.xs[c + 1]):
                self.owners[r, c] = self.owner(r - 1, c)
            else:
                self.owners[r, c] = (r, c)
        return self.owners[r, c]

    def slot(self, piece: Piece) -> Slot:
        return _index(self.ys, piece.centre), _index(self.xs, (piece.x0 + piece.x1) / 2)

    def crosses(self, piece: Piece, r: int) -> bool:
        return any(
            piece.x0 + SNAP < self.xs[k] < piece.x1 - SNAP and self.vwall(k, r)
            for k in range(1, len(self.xs) - 1)
        )


def _index(lines: Sequence[float], value: float) -> int:
    return max(i for i in range(len(lines) - 1) if lines[i] <= value)


def _text_lines(pieces: Sequence[Piece]) -> int:
    """Text lines of one cell: a fragment far enough below the one before starts a new line."""
    count = 0
    last: Piece | None = None
    for p in sorted(pieces, key=lambda p: p.centre):
        if last is None or p.centre - last.centre > LINE_STEP * min(p.height, last.height):
            count += 1
        last = p
    return count


def _cells(grid: _Grid, pieces: Sequence[Piece], taken: Set[int]) -> dict[Slot, list[Piece]] | None:
    """R3 inside test and R4: fragments by owner cell; None when the grid is refused."""
    xs, ys = grid.xs, grid.ys
    inside = [
        p for p in pieces if xs[0] <= (p.x0 + p.x1) / 2 < xs[-1] and ys[0] <= p.centre < ys[-1]
    ]
    if any(p.index in taken for p in inside):
        return None
    cells: dict[Slot, list[Piece]] = {}
    crossing = 0
    for p in inside:
        r, c = grid.slot(p)
        if not (grid.vwall(0, r) and grid.vwall(len(xs) - 1, r)):
            return None  # a row with text is closed on the left and on the right
        crossing += grid.crosses(p, r)
        cells.setdefault(grid.owner(r, c), []).append(p)
    if not cells or crossing > MAX_CROSSING_SHARE * len(inside):
        return None
    return cells


# ---- R5 accept, R6 emit, R7 header -----------------------------------------------------------


def _accepted(grid: _Grid, cells: dict[Slot, list[Piece]]) -> bool:
    slots = {grid.owner(r, c) for r in range(len(grid.ys) - 1) for c in range(len(grid.xs) - 1)}
    rows = sorted({r for r, _ in cells})
    per_row = {r: [ps for (row, _), ps in cells.items() if row == r] for r in rows}
    if (
        len(cells) < MIN_FILLED_SHARE * len(slots)
        or len({c for _, c in cells}) < MIN_RULED_COLS
        or sum(1 for r in rows if len(per_row[r]) >= 2) < MIN_RULED_ROWS
    ):
        return False
    counts = {r: [_text_lines(ps) for ps in per_row[r]] for r in rows}
    if not any(n > 1 for r in rows for n in counts[r]):
        return True
    # Several text lines in one band: a wrapped cell, or rows that no line separates (R5).
    return len(rows) >= MIN_WRAPPED_ROWS and any(len(set(n)) > 1 for n in counts.values())


def _rows(grid: _Grid, cells: dict[Slot, list[Piece]]) -> tuple[list[Row], list[int]]:
    """The rows of the table and the column bands that hold text, both from the owner cells."""
    bands = sorted({r for r, _ in cells})
    cols = sorted({c for _, c in cells})
    col_no = {c: i for i, c in enumerate(cols)}
    last: dict[Slot, int] = {slot: col_no[slot[1]] for slot in cells}
    for r in bands:
        for c in cols:
            owner = grid.owner(r, c)
            if owner in cells and owner[0] == r:
                last[owner] = max(last[owner], col_no[c])
    rows: list[Row] = []
    for r in bands:
        row = Row([])
        for slot, ps in sorted(cells.items()):
            if slot[0] == r:
                row.pieces.extend(ps)
                row.cells[col_no[slot[1]]] = Cell(ps, last[slot])
        rows.append(row)
    return rows, cols


def _header(rows: Sequence[Row], columns: int) -> int:
    """R7: leading rows without a number, kept only when a column of numbers follows them."""
    count = 0
    for row in rows[:MAX_HEADER_ROWS]:
        if len(row.cells) < 2 or any(is_number(cell_text(c)) for c in row.cells.values()):
            break
        count += 1
    body = rows[count:]
    numeric = any(
        numeric_column([cell_text(r.cells[c]) for r in body if c in r.cells])
        for c in range(1, columns)
    )
    return count if numeric else 0


def _ruled(
    hs: list[_Seg], vs: list[_Seg], pieces: Sequence[Piece], taken: Set[int]
) -> Found | None:
    xs = _bands([v.pos for v in vs])
    ys = _bands([h.pos for h in hs] + [min(v.lo for v in vs), max(v.hi for v in vs)])
    if len(xs) < MIN_RULED_COLS + 1 or len(ys) < MIN_RULED_ROWS + 1:
        return None
    grid = _Grid(hs, vs, xs, ys)
    cells = _cells(grid, pieces, taken)
    if cells is None or not _accepted(grid, cells):
        return None
    rows, cols = _rows(grid, cells)
    found = emit(rows, [[xs[c], xs[c + 1]] for c in cols], _header(rows, len(cols)))
    found.table["source"] = "rulings"
    return found


def find_ruled(pieces: Sequence[Piece], rules: Sequence[Rule], taken: Set[int]) -> list[Found]:
    """Tables whose cells are boxed by ruling lines; `taken` holds fragments of other tables."""
    hs = _segments([(r.y0, r.x0, r.x1) for r in rules if r.y0 == r.y1])
    vs = _segments([(r.x0, r.y0, r.y1) for r in rules if r.x0 == r.x1 and r.y0 != r.y1])
    found: list[Found] = []
    used = set(taken)
    for h, v in _grids(hs, vs):
        table = _ruled(h, v, pieces, used)
        if table is not None:
            found.append(table)
            used.update(p.index for p in table.pieces)
    return found
