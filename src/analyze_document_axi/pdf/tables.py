"""Find tables in a page's raw fragments (design T1-T12 of add-table-blocks).

A table is a region of fragments whose cells line up in columns. Detection runs on the raw
`RawLine`s before `join_rows`, because the join glues neighbouring cells with a space and the cell
boundaries are lost. It needs geometry and text only: no PDF library, no model, no drawn lines.

`find_tables` replaces the fragments of each table by one *marker line* at the position of the
table's first fragment: its text is the table (rows joined by newlines, cells by tabs), its `group`
is `-1 - k` (never a MuPDF block index, so no row join and no block merge reaches it) and the
returned mapping gives that group's `Table`. Every other line is returned unchanged and in order.
The function is pure and deterministic.
"""

import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from analyze_document_axi.contracts import Table, TableCell
from analyze_document_axi.pdf.reader import RawLine
from analyze_document_axi.pdf.rows import column_split

ROW_CENTRE_TOL = 0.3  # of the smaller height: two fragments with such centres share a row
MAX_PIECE_OVERLAP = 1.0  # pt: fragments overlapping more than this are never cells of one row
MAX_ROW_GAP = 3.0  # median fragment heights between two rows of one run
MAX_BRIDGE_ROWS = 2  # consecutive rows without a second cell that a run tolerates
MIN_COLUMN_FRAGMENTS = 2  # a column needs this many fragments
EDGE_TOLERANCE = 2.0  # pt a fragment may leave the columns' extent
ABSORB_OVERLAP = 0.4  # of the smaller height: vertical overlap that merges a label row
MARGIN_BAND = 0.12  # top and bottom share of the page where a running head may sit
MAX_HEADER_ROWS = 3
MIN_FULL_ROWS = 3
FULL_ROW_SHARE = 0.6
NUMERIC_SHARE = 0.8
PROSE_WORDS = 6  # a column whose median cell is longer than this is running text

# U+2212 minus and U+2013 en dash: statements print negative amounts with any of them.
NUMERIC = re.compile(
    r"[-+\u2212\u2013]?\(?[-+\u2212\u2013]?"
    r"(?:[A-Za-z]{0,3}[$€£¥]|Rp\.?|IDR|USD|EUR)?\s?\d[\d.,/ ]*\d?\s?"
    r"(?:%|[A-Za-z]{1,3})?\)?(?:\s?[±]\s?\d[\d.,]*)?"
)
PLACEHOLDER = re.compile(r"[-\u2013\u2014\u2212/.*]+|n/?a|N/?A")
LEADER = re.compile(r"(?:\.\s?){4,}")  # `search`
_BREAKS = re.compile(r"[\t\r\n\f\v]+")


@dataclass(frozen=True)
class _Piece:
    """A non-blank fragment and its index in the page's line list."""

    index: int
    line: RawLine

    @property
    def x0(self) -> float:
        return self.line.bbox[0]

    @property
    def x1(self) -> float:
        return self.line.bbox[2]

    @property
    def y0(self) -> float:
        return self.line.bbox[1]

    @property
    def y1(self) -> float:
        return self.line.bbox[3]

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def centre(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class _Cell:
    pieces: list[_Piece]
    last: int  # last column the cell reaches


@dataclass
class _Row:
    pieces: list[_Piece]
    cells: dict[int, _Cell] = field(default_factory=dict[int, _Cell])  # first column -> cell

    @property
    def top(self) -> float:
        return min(p.y0 for p in self.pieces)

    @property
    def bottom(self) -> float:
        return max(p.y1 for p in self.pieces)

    @property
    def left(self) -> float:
        return min(p.x0 for p in self.pieces)

    @property
    def right(self) -> float:
        return max(p.x1 for p in self.pieces)

    @property
    def min_height(self) -> float:
        return min(p.height for p in self.pieces)

    @property
    def candidate(self) -> bool:
        """T3: two or more fragments, not all monospaced, none with a dot leader."""
        return (
            len(self.pieces) >= 2
            and not all(p.line.mono for p in self.pieces)
            and not any(LEADER.search(p.line.text) for p in self.pieces)
        )

    def covered(self) -> set[int]:
        return {c for first, cell in self.cells.items() for c in range(first, cell.last + 1)}


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return min(a1, b1) - max(a0, b0)


# ---- T2 rows ---------------------------------------------------------------------------------


def _build_rows(pieces: Sequence[_Piece], split: float | None) -> list[_Row]:
    """Group fragments into rows by vertical centre, across MuPDF blocks."""
    groups: list[list[_Piece]] = []
    sums: list[float] = []
    tops: list[float] = []  # highest centre of each row, for pruning
    active: list[int] = []  # rows that can still take a fragment, in creation order
    reach = ROW_CENTRE_TOL * max((p.height for p in pieces), default=0.0)
    for piece in sorted(pieces, key=lambda p: (p.centre, p.x0)):
        active = [i for i in active if piece.centre - tops[i] <= reach]
        best: int | None = None
        best_dist = 0.0
        for i in active:
            dist = abs(piece.centre - sums[i] / len(groups[i]))
            if (best is None or dist < best_dist) and _accepts(groups[i], piece, dist, split):
                best, best_dist = i, dist
        if best is None:
            groups.append([piece])
            sums.append(piece.centre)
            tops.append(piece.centre)
            active.append(len(groups) - 1)
        else:
            groups[best].append(piece)
            sums[best] += piece.centre
            tops[best] = max(tops[best], piece.centre)
    rows = [_Row(sorted(g, key=lambda p: (p.x0, p.index))) for g in groups]
    return sorted(rows, key=lambda r: (r.top, r.left))


def _accepts(row: list[_Piece], piece: _Piece, dist: float, split: float | None) -> bool:
    if dist > ROW_CENTRE_TOL * min(piece.height, min(p.height for p in row)):
        return False
    for other in row:
        if _overlap(piece.x0, piece.x1, other.x0, other.x1) > MAX_PIECE_OVERLAP:
            return False
        if (
            split is not None
            and other.line.group != piece.line.group
            and (piece.x1 <= split <= other.x0 or other.x1 <= split <= piece.x0)
        ):
            return False
    return True


# ---- T4 runs ---------------------------------------------------------------------------------


@dataclass
class _Run:
    rows: list[_Row]
    heights: list[float]
    left: float
    right: float
    bridges: int = 0

    def add(self, row: _Row) -> None:
        self.rows.append(row)
        self.heights.extend(p.height for p in row.pieces)
        self.left = min(self.left, row.left)
        self.right = max(self.right, row.right)
        self.bridges = 0 if row.candidate else self.bridges + 1

    def too_far(self, row: _Row) -> bool:
        lowest = max(r.bottom for r in self.rows[-3:])
        return row.top - lowest > MAX_ROW_GAP * statistics.median(self.heights)


def _runs(rows: Sequence[_Row]) -> list[list[_Row]]:
    """Consecutive rows that may form one table, in order of their first row."""
    done: list[_Run] = []
    open_runs: list[_Run] = []
    for row in rows:
        still: list[_Run] = []
        for run in open_runs:
            (done if run.too_far(row) else still).append(run)
        open_runs = still
        joinable = [r for r in open_runs if _overlap(row.left, row.right, r.left, r.right) > 0]
        if not row.candidate:
            for run in [r for r in joinable if r.bridges >= MAX_BRIDGE_ROWS]:
                joinable.remove(run)
                open_runs.remove(run)
                done.append(run)
        if joinable:
            max(joinable, key=lambda r: r.rows[-1].bottom).add(row)
        elif row.candidate:
            run = _Run([], [], row.left, row.right)
            run.add(row)
            open_runs.append(run)
    done.extend(open_runs)
    done.sort(key=lambda r: (r.rows[0].top, r.rows[0].left))
    return [r.rows for r in done]


# ---- T6 columns, T7 cells --------------------------------------------------------------------


def _columns(rows: Sequence[_Row]) -> list[list[float]]:
    """Column x-ranges from the fullest candidate rows; a column needs two fragments."""
    cols: list[list[float]] = []  # [x0, x1, fragments seen]
    for row in sorted((r for r in rows if r.candidate), key=lambda r: -len(r.pieces)):
        for p in row.pieces:
            hits = [c for c in cols if _overlap(c[0], c[1], p.x0, p.x1) > 0]
            if not hits:
                cols.append([p.x0, p.x1, 1.0])
                cols.sort(key=lambda c: c[0])
            elif len(hits) == 1:
                col = hits[0]
                col[2] += 1
                lo, hi = min(col[0], p.x0), max(col[1], p.x1)
                if not any(o is not col and _overlap(o[0], o[1], lo, hi) > 0 for o in cols):
                    col[0], col[1] = lo, hi
    return [c for c in cols if c[2] >= MIN_COLUMN_FRAGMENTS]


def _assign_cells(rows: Sequence[_Row], cols: Sequence[Sequence[float]]) -> int | None:
    """Fill `row.cells`; return the index of the first row with a fragment outside the columns."""
    lo, hi = cols[0][0] - EDGE_TOLERANCE, cols[-1][1] + EDGE_TOLERANCE
    for number, row in enumerate(rows):
        row.cells = {}
        for p in row.pieces:
            hits = [i for i, c in enumerate(cols) if _overlap(c[0], c[1], p.x0, p.x1) > 0]
            if not hits or p.x0 < lo or p.x1 > hi:
                return number
            cell = row.cells.get(hits[0])
            if cell is None:
                row.cells[hits[0]] = _Cell([p], hits[-1])
            else:
                cell.pieces.append(p)
                cell.last = max(cell.last, hits[-1])
        _cap_spans(row)
    return None


def _cap_spans(row: _Row) -> None:
    """A cell never reaches into the first column of the next cell of its row."""
    firsts = sorted(row.cells)
    for here, after in pairwise(firsts):
        row.cells[here].last = min(row.cells[here].last, after - 1)


# ---- T8 absorb, T9 trim ----------------------------------------------------------------------


def _absorb(rows: Sequence[_Row]) -> list[_Row]:
    """Merge a label row printed between two lines of a candidate row into that row (T8)."""
    boxes = [(r.top, r.bottom, r.min_height) for r in rows]
    free = [r.covered() for r in rows]
    gone: set[int] = set()
    for i, row in enumerate(rows):
        if row.candidate:
            continue
        for j in (i - 1, i + 1):
            if not 0 <= j < len(rows) or not rows[j].candidate:
                continue
            top, bottom, _ = boxes[i]
            other_top, other_bottom, other_height = boxes[j]
            overlap = min(bottom, other_bottom) - max(top, other_top)
            if overlap < ABSORB_OVERLAP * min(bottom - top, other_height):
                continue
            if row.covered() & free[j]:
                continue
            _merge(rows[j], row)
            gone.add(i)
            break
    return [r for i, r in enumerate(rows) if i not in gone]


def _merge(target: _Row, other: _Row) -> None:
    target.pieces = sorted(target.pieces + other.pieces, key=lambda p: (p.x0, p.index))
    for first, cell in other.cells.items():
        mine = target.cells.get(first)
        if mine is None:
            target.cells[first] = cell
        else:
            mine.pieces.extend(cell.pieces)
            mine.last = max(mine.last, cell.last)


def _trim(rows: Sequence[_Row], page_height: float) -> list[_Row]:
    """Drop one-cell rows at both ends and running heads or feet in the page margins (T9)."""
    kept = list(rows)
    while kept:
        if len(kept[0].cells) < 2:
            kept.pop(0)
        elif len(kept[-1].cells) < 2:
            kept.pop()
        elif len(kept) > 1 and _stray(kept[0], kept[1], page_height, top=True):
            kept.pop(0)
        elif len(kept) > 1 and _stray(kept[-1], kept[-2], page_height, top=False):
            kept.pop()
        else:
            break
    return kept


def _stray(row: _Row, neighbour: _Row, page_height: float, *, top: bool) -> bool:
    """An end row in the top or bottom margin band, set apart from its neighbour by a gap."""
    if page_height <= 0:
        return False
    centre = (row.top + row.bottom) / 2
    if centre < MARGIN_BAND * page_height if top else centre > (1 - MARGIN_BAND) * page_height:
        gap = neighbour.top - row.bottom if top else row.top - neighbour.bottom
        return gap > row.min_height
    return False


# ---- T10 header, T11 accept ------------------------------------------------------------------


def _text(cell: _Cell) -> str:
    """Fragments of a cell top to bottom, then left to right, joined by one space."""
    ordered = sorted(cell.pieces, key=lambda p: (round(p.centre), p.x0, p.index))
    return " ".join(_BREAKS.sub(" ", p.line.text).strip() for p in ordered).strip()


def _is_number(text: str) -> bool:
    return NUMERIC.fullmatch(text.strip()) is not None


def _header_rows(rows: Sequence[_Row]) -> int:
    count = 0
    for row in rows[:MAX_HEADER_ROWS]:
        if len(row.cells) < 2 or any(_is_number(_text(c)) for c in row.cells.values()):
            break
        count += 1
    return count


def _accepted(rows: Sequence[_Row], columns: int, header: int) -> bool:
    multi = sum(1 for r in rows if len(r.cells) >= 2)
    full = sum(1 for r in rows if len(r.covered()) == columns)
    if full < MIN_FULL_ROWS or full < FULL_ROW_SHARE * multi:
        return False
    body = rows[header:]
    if sum(1 for r in body if len(r.cells) >= 2) < 2:
        return False
    by_column = [[_text(r.cells[c]) for r in body if c in r.cells] for c in range(columns)]
    if not any(_numeric_column(texts) for texts in by_column[1:]):
        return False
    prose = sum(
        1
        for texts in by_column
        if texts and statistics.median(len(t.split()) for t in texts) > PROSE_WORDS
    )
    return prose <= 1


def _numeric_column(texts: Sequence[str]) -> bool:
    values = [t for t in texts if not PLACEHOLDER.fullmatch(t.strip())]
    return len(values) >= 2 and sum(map(_is_number, values)) >= NUMERIC_SHARE * len(values)


# ---- T12 emit --------------------------------------------------------------------------------


@dataclass
class _Found:
    pieces: list[_Piece]
    table: Table
    text: str


def _grid(run: Sequence[_Row], page_height: float) -> list[_Found]:
    """Tables in one run; a cut row splits the run and each side is tried again (T5-T11)."""
    found: list[_Found] = []
    stack = [list(run)]
    while stack:
        rows = stack.pop()
        while rows and not rows[-1].candidate:
            rows.pop()
        while rows and not rows[0].candidate:
            rows.pop(0)
        if sum(1 for r in rows if r.candidate) < MIN_FULL_ROWS:
            continue
        cols = _columns(rows)
        if len(cols) < 2:
            continue
        cut = _assign_cells(rows, cols)
        if cut is not None:
            stack.extend([rows[cut + 1 :], rows[:cut]])
            continue
        kept = _trim(_absorb(rows), page_height)
        header = _header_rows(kept)
        if kept and _accepted(kept, len(cols), header):
            found.append(_emit(kept, cols, header))
    return found


def _emit(rows: Sequence[_Row], cols: Sequence[Sequence[float]], header: int) -> _Found:
    pieces = sorted((p for r in rows for p in r.pieces), key=lambda p: p.index)
    names = [
        " ".join(
            _text(cell)
            for row in rows[:header]
            for first, cell in sorted(row.cells.items())
            if first <= c <= cell.last
        )
        for c in range(len(cols))
    ]
    cells: list[TableCell] = []
    lines: list[str] = []
    for number, row in enumerate(rows):
        texts = [""] * len(cols)
        for first, cell in sorted(row.cells.items()):
            texts[first] = _text(cell)
            cells.append(
                {
                    "row": number,
                    "col": first,
                    "span": cell.last - first + 1,
                    "bbox": _box(cell.pieces),
                    "text": texts[first],
                }
            )
        lines.append("\t".join(texts))
    table: Table = {
        "rows": len(rows),
        "cols": len(cols),
        "header_rows": header,
        "columns": names,
        "col_x": [[round(c[0], 1), round(c[1], 1)] for c in cols],
        "cells": cells,
        "source": "geometry",
    }
    return _Found(pieces, table, "\n".join(lines))


def _box(pieces: Sequence[_Piece]) -> list[float]:
    return [
        round(min(p.x0 for p in pieces), 1),
        round(min(p.y0 for p in pieces), 1),
        round(max(p.x1 for p in pieces), 1),
        round(max(p.y1 for p in pieces), 1),
    ]


def _marker(found: _Found, group: int) -> RawLine:
    main = max(found.pieces, key=lambda p: sum(1 for ch in p.line.text if not ch.isspace()))
    x0, y0, x1, y1 = _box(found.pieces)
    return RawLine(
        text=found.text,
        bbox=(x0, y0, x1, y1),
        font=main.line.font,
        size=main.line.size,
        bold=main.line.bold,
        mono=False,
        group=group,
        rebuilt=False,
    )


def find_tables(
    lines: Sequence[RawLine], page_width: float, page_height: float
) -> tuple[list[RawLine], dict[int, Table]]:
    """The page's lines with each table replaced by a marker line, and the tables by group."""
    pieces = [_Piece(i, ln) for i, ln in enumerate(lines) if ln.text.strip()]
    split = column_split([p.line for p in pieces], page_width)
    found = [f for run in _runs(_build_rows(pieces, split)) for f in _grid(run, page_height)]
    found.sort(key=lambda f: f.pieces[0].index)
    owner = {p.index: k for k, f in enumerate(found) for p in f.pieces}
    markers = {k: _marker(f, -1 - k) for k, f in enumerate(found)}
    out: list[RawLine] = []
    for i, line in enumerate(lines):
        k = owner.get(i)
        if k is None:
            out.append(line)
        elif i == found[k].pieces[0].index:
            out.append(markers[k])
    return out, {-1 - k: f.table for k, f in enumerate(found)}
