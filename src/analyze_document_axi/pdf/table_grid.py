"""The text-layer rule: columns, cells, header and accept test of a run (design T5-T11).

`grid_tables` turns one run of rows (`table_rows.runs`) into tables whose cells line up in columns
and hold a column of numbers. Pure geometry and text: no PDF library, no model.
"""

import re
import statistics
from collections.abc import Sequence
from itertools import pairwise

from analyze_document_axi.pdf.table_emit import Found, emit
from analyze_document_axi.pdf.table_rows import Cell, Row, cell_text, overlap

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


# ---- T6 columns, T7 cells --------------------------------------------------------------------


def columns(rows: Sequence[Row]) -> list[list[float]]:
    """Column x-ranges from the fullest candidate rows; a column needs two fragments."""
    cols: list[list[float]] = []  # [x0, x1, fragments seen]
    for row in sorted((r for r in rows if r.candidate), key=lambda r: -len(r.pieces)):
        for p in row.pieces:
            hits = [c for c in cols if overlap(c[0], c[1], p.x0, p.x1) > 0]
            if not hits:
                cols.append([p.x0, p.x1, 1.0])
                cols.sort(key=lambda c: c[0])
            elif len(hits) == 1:
                col = hits[0]
                col[2] += 1
                lo, hi = min(col[0], p.x0), max(col[1], p.x1)
                if not any(o is not col and overlap(o[0], o[1], lo, hi) > 0 for o in cols):
                    col[0], col[1] = lo, hi
    return [c for c in cols if c[2] >= MIN_COLUMN_FRAGMENTS]


def assign_cells(rows: Sequence[Row], cols: Sequence[Sequence[float]]) -> int | None:
    """Fill `row.cells`; return the index of the first row with a fragment outside the columns."""
    lo, hi = cols[0][0] - EDGE_TOLERANCE, cols[-1][1] + EDGE_TOLERANCE
    for number, row in enumerate(rows):
        row.cells = {}
        for p in row.pieces:
            hits = [i for i, c in enumerate(cols) if overlap(c[0], c[1], p.x0, p.x1) > 0]
            if not hits or p.x0 < lo or p.x1 > hi:
                return number
            cell = row.cells.get(hits[0])
            if cell is None:
                row.cells[hits[0]] = Cell([p], hits[-1])
            else:
                cell.pieces.append(p)
                cell.last = max(cell.last, hits[-1])
        cap_spans(row)
    return None


def cap_spans(row: Row) -> None:
    """A cell never reaches into the first column of the next cell of its row."""
    firsts = sorted(row.cells)
    for here, after in pairwise(firsts):
        row.cells[here].last = min(row.cells[here].last, after - 1)


# ---- T8 absorb, T9 trim ----------------------------------------------------------------------


def absorb(rows: Sequence[Row]) -> list[Row]:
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
            merge_rows(rows[j], row)
            gone.add(i)
            break
    return [r for i, r in enumerate(rows) if i not in gone]


def merge_rows(target: Row, other: Row) -> None:
    target.pieces = sorted(target.pieces + other.pieces, key=lambda p: (p.x0, p.index))
    for first, cell in other.cells.items():
        mine = target.cells.get(first)
        if mine is None:
            target.cells[first] = cell
        else:
            mine.pieces.extend(cell.pieces)
            mine.last = max(mine.last, cell.last)


def _trim(rows: Sequence[Row], page_height: float) -> list[Row]:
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


def _stray(row: Row, neighbour: Row, page_height: float, *, top: bool) -> bool:
    """An end row in the top or bottom margin band, set apart from its neighbour by a gap."""
    if page_height <= 0:
        return False
    centre = (row.top + row.bottom) / 2
    if centre < MARGIN_BAND * page_height if top else centre > (1 - MARGIN_BAND) * page_height:
        gap = neighbour.top - row.bottom if top else row.top - neighbour.bottom
        return gap > row.min_height
    return False


# ---- T10 header, T11 accept ------------------------------------------------------------------


def is_number(text: str) -> bool:
    return NUMERIC.fullmatch(text.strip()) is not None


def _header_rows(rows: Sequence[Row]) -> int:
    count = 0
    for row in rows[:MAX_HEADER_ROWS]:
        if len(row.cells) < 2 or any(is_number(cell_text(c)) for c in row.cells.values()):
            break
        count += 1
    return count


def _accepted(rows: Sequence[Row], columns: int, header: int) -> bool:
    multi = sum(1 for r in rows if len(r.cells) >= 2)
    full = sum(1 for r in rows if len(r.covered()) == columns)
    if full < MIN_FULL_ROWS or full < FULL_ROW_SHARE * multi:
        return False
    body = rows[header:]
    if sum(1 for r in body if len(r.cells) >= 2) < 2:
        return False
    by_column = [[cell_text(r.cells[c]) for r in body if c in r.cells] for c in range(columns)]
    if not any(numeric_column(texts) for texts in by_column[1:]):
        return False
    prose = sum(
        1
        for texts in by_column
        if texts and statistics.median(len(t.split()) for t in texts) > PROSE_WORDS
    )
    return prose <= 1


def numeric_column(texts: Sequence[str]) -> bool:
    values = [t for t in texts if not PLACEHOLDER.fullmatch(t.strip())]
    return len(values) >= 2 and sum(map(is_number, values)) >= NUMERIC_SHARE * len(values)


def grid_tables(run: Sequence[Row], page_height: float) -> list[Found]:
    """Tables in one run; a cut row splits the run and each side is tried again (T5-T11)."""
    found: list[Found] = []
    stack = [list(run)]
    while stack:
        rows = stack.pop()
        while rows and not rows[-1].candidate:
            rows.pop()
        while rows and not rows[0].candidate:
            rows.pop(0)
        if sum(1 for r in rows if r.candidate) < MIN_FULL_ROWS:
            continue
        cols = columns(rows)
        if len(cols) < 2:
            continue
        cut = assign_cells(rows, cols)
        if cut is not None:
            stack.extend([rows[cut + 1 :], rows[:cut]])
            continue
        kept = _trim(absorb(rows), page_height)
        header = _header_rows(kept)
        if kept and _accepted(kept, len(cols), header):
            found.append(emit(kept, cols, header))
    return found
