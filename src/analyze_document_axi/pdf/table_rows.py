"""Rows and runs of fragments (design T2-T4 of add-table-blocks; split out by add-table-rulings).

The shared pieces of table detection: `Piece` (a non-blank fragment with its index), `Row` and
`Cell`, the grouping of fragments into rows by vertical centre and the runs of consecutive rows
that may form one table. Pure geometry: no PDF library, no model.
"""

import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field

from analyze_document_axi.pdf.reader import RawLine

ROW_CENTRE_TOL = 0.3  # of the smaller height: two fragments with such centres share a row
MAX_PIECE_OVERLAP = 1.0  # pt: fragments overlapping more than this are never cells of one row
MAX_ROW_GAP = 3.0  # median fragment heights between two rows of one run
MAX_BRIDGE_ROWS = 2  # consecutive rows without a second cell that a run tolerates
LEADER = re.compile(r"(?:\.\s?){4,}")  # `search`
BREAKS = re.compile(r"[\t\r\n\f\v]+")


@dataclass(frozen=True)
class Piece:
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
class Cell:
    pieces: list[Piece]
    last: int  # last column the cell reaches


@dataclass
class Row:
    pieces: list[Piece]
    cells: dict[int, Cell] = field(default_factory=dict[int, Cell])  # first column -> cell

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


def overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return min(a1, b1) - max(a0, b0)


# ---- T2 rows ---------------------------------------------------------------------------------


def build_rows(pieces: Sequence[Piece], split: float | None) -> list[Row]:
    """Group fragments into rows by vertical centre, across MuPDF blocks."""
    groups: list[list[Piece]] = []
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
    rows = [Row(sorted(g, key=lambda p: (p.x0, p.index))) for g in groups]
    return sorted(rows, key=lambda r: (r.top, r.left))


def _accepts(row: list[Piece], piece: Piece, dist: float, split: float | None) -> bool:
    if dist > ROW_CENTRE_TOL * min(piece.height, min(p.height for p in row)):
        return False
    for other in row:
        if overlap(piece.x0, piece.x1, other.x0, other.x1) > MAX_PIECE_OVERLAP:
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
    rows: list[Row]
    heights: list[float]
    left: float
    right: float
    bridges: int = 0

    def add(self, row: Row) -> None:
        self.rows.append(row)
        self.heights.extend(p.height for p in row.pieces)
        self.left = min(self.left, row.left)
        self.right = max(self.right, row.right)
        self.bridges = 0 if row.candidate else self.bridges + 1

    def too_far(self, row: Row) -> bool:
        lowest = max(r.bottom for r in self.rows[-3:])
        return row.top - lowest > MAX_ROW_GAP * statistics.median(self.heights)


def runs(rows: Sequence[Row]) -> list[list[Row]]:
    """Consecutive rows that may form one table, in order of their first row."""
    done: list[_Run] = []
    open_runs: list[_Run] = []
    for row in rows:
        still: list[_Run] = []
        for run in open_runs:
            (done if run.too_far(row) else still).append(run)
        open_runs = still
        joinable = [r for r in open_runs if overlap(row.left, row.right, r.left, r.right) > 0]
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


def pieces_text(pieces: Sequence[Piece]) -> str:
    """Fragments top to bottom, then left to right, joined by one space."""
    ordered = sorted(pieces, key=lambda p: (round(p.centre), p.x0, p.index))
    return " ".join(BREAKS.sub(" ", p.line.text).strip() for p in ordered).strip()


def cell_text(cell: Cell) -> str:
    """The text of one cell."""
    return pieces_text(cell.pieces)
