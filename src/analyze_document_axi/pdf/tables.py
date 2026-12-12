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
The function is pure and deterministic.

The rule is split by group: `table_rows` (T2-T4: pieces, rows, runs), `table_grid` (T5-T11: columns,
cells, header, accept) and `table_emit` (T12: the `Table` record and the marker line).
"""

from collections.abc import Sequence

from analyze_document_axi.contracts import Table
from analyze_document_axi.pdf.reader import RawLine, Rule
from analyze_document_axi.pdf.rows import column_split
from analyze_document_axi.pdf.table_emit import marker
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
    "find_tables",
]

# The rule tests (`tests/test_tables.py`) import these two under their old private names.
_Piece = Piece
_build_rows = build_rows


def find_tables(
    lines: Sequence[RawLine],
    page_width: float,
    page_height: float,
    rules: Sequence[Rule] = (),
) -> tuple[list[RawLine], dict[int, Table]]:
    """The page's lines with each table replaced by a marker line, and the tables by group."""
    pieces = [Piece(i, ln) for i, ln in enumerate(lines) if ln.text.strip()]
    split = column_split([p.line for p in pieces], page_width)
    found = [f for run in runs(build_rows(pieces, split)) for f in grid_tables(run, page_height)]
    if rules:
        found += find_ruled(pieces, rules, {p.index for f in found for p in f.pieces})
    found.sort(key=lambda f: f.pieces[0].index)
    owner = {p.index: k for k, f in enumerate(found) for p in f.pieces}
    markers = {k: marker(f, -1 - k) for k, f in enumerate(found)}
    out: list[RawLine] = []
    for i, line in enumerate(lines):
        k = owner.get(i)
        if k is None:
            out.append(line)
        elif i == found[k].pieces[0].index:
            out.append(markers[k])
    return out, {-1 - k: f.table for k, f in enumerate(found)}
