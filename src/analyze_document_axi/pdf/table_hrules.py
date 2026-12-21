"""Tables framed by horizontal lines (rule B of add-word-table-rules).

`find_hruled` turns three or more horizontal lines of one extent, touched by no vertical line, and a
table caption next to them into a table: the text between the first and the last line is read as
rows and columns, and the lines only mark where one band of rows ends and the next begins. Every
band must give evidence for its rows (a column of numbers, running text that makes it one row, or
columns of the same length side by side); a band that gives none refuses the whole frame, because a
paragraph, a list, a listing or an algorithm stored as a table would damage its text. It runs after
the other rules and only adds tables: fragments that already belong to a table are never used.
Pure geometry and text: no PDF library, no model.
"""

import re
from bisect import bisect_right
from collections.abc import Sequence, Set
from dataclasses import dataclass
from itertools import pairwise

from analyze_document_axi.pdf.reader import Rule
from analyze_document_axi.pdf.table_bands import (
    Line,
    lines_of,
    numeric_lines,
    running_text,
    same_rows,
    width,
)
from analyze_document_axi.pdf.table_emit import Found, emit
from analyze_document_axi.pdf.table_grid import (
    FULL_ROW_SHARE,
    MAX_HEADER_ROWS,
    absorb,
    assign_cells,
    cap_spans,
    columns,
    is_number,
    merge_rows,
)
from analyze_document_axi.pdf.table_rows import Piece, Row, build_rows, cell_text, overlap
from analyze_document_axi.pdf.table_rulings import SNAP, segments, touch

MIN_FRAME_RULES = 3  # lines of one extent that make a frame
MIN_FRAME_WIDTH = 60.0  # pt: a shorter line is a rule under a heading, not a frame line
EXTENT_TOL = 4.0  # pt: lines whose ends differ by less have one extent
CAPTION_GAP = 40.0  # pt: the table caption stands this close above or below the frame
MIN_BODY_ROWS = 2  # rows below the header that hold two or more cells
# C1: after `Table`/`TABLE` the number may be a roman numeral that no letter or digit follows.
TABLE_LABEL = re.compile(r"(?:Table|TABLE)\s+(?:(?:[A-Z]\.?)?\d+(?:\.\d+)*|[IVXL]+(?![A-Za-z0-9]))")

Rung = tuple[float, float, float]  # position (y), first x, last x of one horizontal line


@dataclass(frozen=True)
class _Frame:
    lo: float  # extent of the topmost line
    hi: float
    rungs: list[float]  # y of every line, top to bottom

    @property
    def top(self) -> float:
        return self.rungs[0]

    @property
    def bottom(self) -> float:
        return self.rungs[-1]


# ---- B1 frames -------------------------------------------------------------------------------


def _frames(rules: Sequence[Rule], pieces: Sequence[Piece]) -> list[_Frame]:
    """B1: groups of at least `MIN_FRAME_RULES` loose horizontal lines of one extent."""
    hs = segments([(r.y0, r.x0, r.x1) for r in rules if r.y0 == r.y1])
    vs = segments([(r.x0, r.y0, r.y1) for r in rules if r.x0 == r.x1 and r.y0 != r.y1])
    loose: list[Rung] = [
        (h.pos, h.lo, h.hi)
        for h in hs
        if h.hi - h.lo >= MIN_FRAME_WIDTH and not any(touch(h, v) for v in vs)
    ]
    groups: list[list[Rung]] = []
    for rung in sorted(loose, key=lambda r: (r[1], r[2], r[0])):
        for group in groups:
            if (
                abs(group[0][1] - rung[1]) <= EXTENT_TOL
                and abs(group[0][2] - rung[2]) <= EXTENT_TOL
            ):
                group.append(rung)
                break
        else:
            groups.append([rung])
    frames: list[_Frame] = []
    for group in groups:
        if len(group) >= MIN_FRAME_RULES:
            group.sort()
            frames.extend(_split(_distinct(group), pieces))
    return sorted(frames, key=lambda f: (f.top, f.lo))


def _distinct(group: list[Rung]) -> list[Rung]:
    """The lines of a group top to bottom; a line within `SNAP` of the one before is dropped."""
    out = [group[0]]
    for rung in group[1:]:
        if rung[0] - out[-1][0] > SNAP:
            out.append(rung)
    return out


def _split(group: list[Rung], pieces: Sequence[Piece]) -> list[_Frame]:
    """Frames of one group, cut where a table caption stands between two neighbouring lines.

    Two tables of one width stand one above the other with their lines of one extent; a caption
    between two lines is the label of the next (or the last) table, so the lines are not one
    frame. Without such a caption the group is one frame.
    """
    lo, hi = group[0][1], group[0][2]
    captions = [p.centre for p in pieces if _label(p) and p.x1 > lo and p.x0 < hi]
    parts: list[list[Rung]] = [[group[0]]]
    for above, below in pairwise(group):
        if any(above[0] < c < below[0] for c in captions):
            parts.append([])
        parts[-1].append(below)
    return [
        _Frame(part[0][1], part[0][2], [rung[0] for rung in part])
        for part in parts
        if len(part) >= MIN_FRAME_RULES
    ]


def _label(piece: Piece) -> bool:
    return TABLE_LABEL.match(piece.line.text.strip()) is not None


# ---- B2 inside, B3 caption -------------------------------------------------------------------


def _inside(frame: _Frame, pieces: Sequence[Piece]) -> list[Piece]:
    return [
        p
        for p in pieces
        if frame.top <= p.centre < frame.bottom
        and frame.lo - SNAP <= (p.x0 + p.x1) / 2 <= frame.hi + SNAP
    ]


def _captioned(frame: _Frame, pieces: Sequence[Piece]) -> bool:
    return any(
        _label(p)
        and p.x1 > frame.lo
        and p.x0 < frame.hi
        and (0 <= frame.top - p.y1 <= CAPTION_GAP or 0 <= p.y0 - frame.bottom <= CAPTION_GAP)
        for p in pieces
    )


# ---- B4 columns, B5 bands --------------------------------------------------------------------


def _covered(rows: Sequence[Row], cols: Sequence[Sequence[float]]) -> bool:
    """True when each fragment lies in columns that its cell reaches (no cut-short span)."""
    for row in rows:
        for first, cell in row.cells.items():
            for p in cell.pieces:
                hits = [i for i, c in enumerate(cols) if overlap(c[0], c[1], p.x0, p.x1) > 0]
                if hits[0] < first or hits[-1] > cell.last:
                    return False
    return True


def _bands(frame: _Frame, rows: Sequence[Row]) -> list[list[Row]]:
    """The rows between each two neighbouring lines of the frame; bands without rows are gone."""
    bands: list[list[Row]] = [[] for _ in frame.rungs[1:]]
    for row in rows:
        mid = (row.top + row.bottom) / 2
        bands[min(max(bisect_right(frame.rungs, mid) - 1, 0), len(bands) - 1)].append(row)
    return [band for band in bands if band]


def _lines(band: Sequence[Row]) -> dict[int, list[Line]]:
    """The text lines of each column of a band, by the first column of their cells."""
    pieces: dict[int, list[Piece]] = {}
    for row in band:
        for first, cell in row.cells.items():
            pieces.setdefault(first, []).extend(cell.pieces)
    return {first: lines_of(ps) for first, ps in sorted(pieces.items())}


def _widest(rows: Sequence[Row]) -> dict[int, float]:
    """The widest line of any cell that starts in each column (the room of rule N)."""
    out: dict[int, float] = {}
    for row in rows:
        for first, cell in row.cells.items():
            for line in lines_of(cell.pieces):
                out[first] = max(out.get(first, 0.0), width(line))
    return out


def _settle_band(band: list[Row], first: bool, widest: dict[int, float]) -> list[Row] | None:
    """B5: the rows of one band, or None when the band gives no evidence for any reading."""
    lines = _lines(band)
    if first or len(band) == 1 or any(numeric_lines(ls) for ls in lines.values()):
        return absorb(band)
    if any(running_text(ls, widest[c]) for c, ls in lines.items()):
        head = band[0]
        for row in band[1:]:
            merge_rows(head, row)
        cap_spans(head)
        return [head]
    if len(lines) == 1 or same_rows(list(lines.values()), 1):
        return absorb(band)
    return None


# ---- B6 header, B7 accept --------------------------------------------------------------------


def _header(first: Sequence[Row]) -> int:
    """B6: the rows of the first band when at most three and none of their cells is a number."""
    if len(first) > MAX_HEADER_ROWS:
        return 0
    if any(is_number(cell_text(c)) for row in first for c in row.cells.values()):
        return 0
    return len(first)


def _accepted(rows: Sequence[Row], columns: int, header: int) -> bool:
    multi = sum(1 for r in rows if len(r.cells) >= 2)
    full = sum(1 for r in rows if len(r.covered()) == columns)
    if full < MIN_BODY_ROWS or full < FULL_ROW_SHARE * multi:
        return False
    return sum(1 for r in rows[header:] if len(r.cells) >= 2) >= MIN_BODY_ROWS


def _framed(frame: _Frame, inside: Sequence[Piece]) -> Found | None:
    """B4 to B7 on the fragments of one frame; None when the frame is refused."""
    rows = build_rows(inside, None)
    cols = columns(rows)
    if len(cols) < 2 or assign_cells(rows, cols) is not None or not _covered(rows, cols):
        return None
    widest = _widest(rows)
    kept: list[Row] = []
    header = 0
    for number, band in enumerate(_bands(frame, rows)):
        settled = _settle_band(band, number == 0, widest)
        if settled is None:
            return None
        if number == 0:
            header = _header(settled)
        kept.extend(settled)
    if not _accepted(kept, len(cols), header):
        return None
    found = emit(kept, cols, header)
    found.table["source"] = "hrules"
    return found


def find_hruled(pieces: Sequence[Piece], rules: Sequence[Rule], taken: Set[int]) -> list[Found]:
    """Tables framed by horizontal lines; `taken` holds fragments of other tables.

    A fragment is in at most one returned table, and a refused frame leaves every fragment alone.
    """
    used = set(taken)
    found: list[Found] = []
    for frame in _frames(rules, pieces):
        inside = _inside(frame, pieces)
        if not inside or any(p.index in used for p in inside) or all(p.line.mono for p in inside):
            continue
        if not _captioned(frame, pieces):
            continue
        table = _framed(frame, inside)
        if table is not None:
            found.append(table)
            used.update(p.index for p in table.pieces)
    return found
