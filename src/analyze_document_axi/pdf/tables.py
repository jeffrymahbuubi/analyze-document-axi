"""Find tables in a page's raw fragments (design T1-T12 of add-table-blocks).

A table is a region of fragments whose cells line up in columns. Detection runs on the raw
`RawLine`s before `join_rows`, because the join glues neighbouring cells with a space and the cell
boundaries are lost. It needs geometry and text only: no PDF library and no model. Ruled grids
among `rules` add tables where the text-layer rule found none (`pdf/table_rulings.py`, design of
add-table-rulings).

`find_tables` replaces the fragments of each table by one *marker line* at the position of the
table's first fragment: its text is the table (rows joined by newlines, cells by tabs), its `group`
is `-1 - k` (never a MuPDF block index, so no row join and no block merge reaches it) and the
returned mapping gives that group's `Table`. Every other line is returned unchanged and in order.
The functions are pure and deterministic.

`find_tables` is `place_tables(detect_tables(...))`. A caller that sees all pages can run `settle`
between the two: a ruled grid that holds too few rows (rule P) is accepted when the grid it
continues on the next or the previous page supports it (rule S of link-tables-across-pages).

Frames of horizontal lines with a table caption add tables too (`pdf/table_hrules.py`).

The rule is split by group: `table_rows` (T2-T4: pieces, rows, runs), `table_grid` (T5-T11: columns,
cells, header, accept) and `table_emit` (T12: the `Table` record and the marker line).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from analyze_document_axi.contracts import Edge, Table
from analyze_document_axi.pdf.reader import RawLine, Rule
from analyze_document_axi.pdf.rows import column_split
from analyze_document_axi.pdf.table_emit import Found, marker
from analyze_document_axi.pdf.table_grid import (
    ABSORB_OVERLAP,
    EDGE_TOLERANCE,
    FULL_ROW_SHARE,
    MARGIN_BAND,
    MAX_HEADER_ROWS,
    MIN_COLUMN_FRAGMENTS,
    MIN_FULL_ROWS,
    NUMERIC,
    NUMERIC_SHARE,
    PLACEHOLDER,
    PROSE_WORDS,
    grid_tables,
)
from analyze_document_axi.pdf.table_hrules import find_hruled
from analyze_document_axi.pdf.table_rows import (
    LEADER,
    MAX_BRIDGE_ROWS,
    MAX_PIECE_OVERLAP,
    MAX_ROW_GAP,
    ROW_CENTRE_TOL,
    Piece,
    build_rows,
    runs,
)
from analyze_document_axi.pdf.table_rulings import find_ruled

__all__ = [
    "ABSORB_OVERLAP",
    "EDGE_TOLERANCE",
    "FULL_ROW_SHARE",
    "LEADER",
    "MARGIN_BAND",
    "MAX_BRIDGE_ROWS",
    "MAX_HEADER_ROWS",
    "MAX_PIECE_OVERLAP",
    "MAX_ROW_GAP",
    "MIN_COLUMN_FRAGMENTS",
    "MIN_FULL_ROWS",
    "NUMERIC",
    "NUMERIC_SHARE",
    "PLACEHOLDER",
    "PROSE_WORDS",
    "ROW_CENTRE_TOL",
    "SETTLE_COLUMN_TOLERANCE",
    "SETTLE_MIN_ROWS",
    "PageTables",
    "detect_tables",
    "find_tables",
    "place_tables",
    "settle",
]

# The rule tests (`tests/test_tables.py`) import these two under their old private names.
_Piece = Piece
_build_rows = build_rows


SETTLE_COLUMN_TOLERANCE = 2.0  # pt: column lines of two facing grids may differ this much
SETTLE_MIN_ROWS = 3  # rows with text of a pending grid and its neighbour together


@dataclass
class PageTables:
    """What `detect_tables` found on one page: its lines, its tables and its pending grids."""

    lines: Sequence[RawLine]
    found: list[Found]
    pending: list[Found] = field(default_factory=list[Found])


def detect_tables(
    lines: Sequence[RawLine],
    page_width: float,
    page_height: float,
    rules: Sequence[Rule] = (),
) -> PageTables:
    """The tables of a page and its pending grids (rule P); the lines are not touched yet."""
    pieces = [Piece(i, ln) for i, ln in enumerate(lines) if ln.text.strip()]
    split = column_split([p.line for p in pieces], page_width)
    found = [f for run in runs(build_rows(pieces, split)) for f in grid_tables(run, page_height)]
    pending: list[Found] = []
    if rules:
        found += find_ruled(pieces, rules, {p.index for f in found for p in f.pieces}, pending)
        found += find_hruled(pieces, rules, {p.index for f in (*found, *pending) for p in f.pieces})
    return PageTables(lines, found, pending)


_NEIGHBOURS: tuple[tuple[int, Edge, Edge], ...] = ((1, "bottom", "top"), (-1, "top", "bottom"))


def _facing(grid: Found, edge: Edge, other: PageTables) -> bool:
    """Whether `other` holds a ruled table that has `edge` open, in the same columns as `grid`."""
    cols = grid.table["col_x"]
    return any(
        edge in t.table.get("open", [])
        and t.table["source"] == "rulings"
        and len(t.table["col_x"]) == len(cols)
        and all(
            abs(a - b) <= SETTLE_COLUMN_TOLERANCE
            for mine, theirs in zip(cols, t.table["col_x"], strict=True)
            for a, b in zip(mine, theirs, strict=True)
        )
        and grid.rows_with_text + t.rows_with_text >= SETTLE_MIN_ROWS
        and (grid.differing or t.differing)
        for t in other.found
    )


def settle(pages: Sequence[PageTables | None]) -> None:
    """Rule S: accept the pending grids that a neighbouring page supports, in place.

    A rotated page is `None` and has no neighbours. An accepted grid may support its other
    neighbour, so the pages are scanned again until nothing changes.
    """
    changed = True
    while changed:
        changed = False
        for i, page in enumerate(pages):
            if page is None:
                continue
            for grid in list(page.pending):
                taken = {p.index for f in page.found for p in f.pieces}
                if any(p.index in taken for p in grid.pieces):
                    page.pending.remove(grid)  # another table took its text meanwhile
                    continue
                for step, mine, theirs in _NEIGHBOURS:
                    other = pages[i + step] if 0 <= i + step < len(pages) else None
                    if (
                        other is not None
                        and mine in grid.table.get("open", [])
                        and _facing(grid, theirs, other)
                    ):
                        page.pending.remove(grid)
                        page.found.append(grid)
                        changed = True
                        break


def place_tables(page: PageTables) -> tuple[list[RawLine], dict[int, Table]]:
    """The page's lines with each table replaced by a marker line, and the tables by group."""
    found = sorted(page.found, key=lambda f: f.pieces[0].index)
    owner = {p.index: k for k, f in enumerate(found) for p in f.pieces}
    markers = {k: marker(f, -1 - k) for k, f in enumerate(found)}
    out: list[RawLine] = []
    for i, line in enumerate(page.lines):
        k = owner.get(i)
        if k is None:
            out.append(line)
        elif i == found[k].pieces[0].index:
            out.append(markers[k])
    return out, {-1 - k: f.table for k, f in enumerate(found)}


def find_tables(
    lines: Sequence[RawLine],
    page_width: float,
    page_height: float,
    rules: Sequence[Rule] = (),
) -> tuple[list[RawLine], dict[int, Table]]:
    """The page's lines with each table replaced by a marker line, and the tables by group."""
    return place_tables(detect_tables(lines, page_width, page_height, rules))
