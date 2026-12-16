"""Pending grids and settle (rule S) of link-tables-across-pages.

A ruled grid that holds too few rows for wrapped cells is kept apart (rule P) and accepted when the
grid it continues on the next or the previous page supports it (rule S): a matching open edge, the
same columns, three rows with text together and a row of cells with unequal line counts. The
geometry is hand-built or drawn with `make_pdf` and read with `read_pdf`; the rule's other
conditions are checked on `Found` records made by hand. Invented data only.
"""

from collections.abc import Sequence
from pathlib import Path

from analyze_document_axi.contracts import Edge, Table
from analyze_document_axi.pdf.reader import Rule, read_pdf
from analyze_document_axi.pdf.table_emit import Found
from analyze_document_axi.pdf.table_rows import Piece
from analyze_document_axi.pdf.tables import (
    SETTLE_COLUMN_TOLERANCE,
    SETTLE_MIN_ROWS,
    PageTables,
    detect_tables,
    find_tables,
    place_tables,
    settle,
)
from helpers import Text, make_pdf
from test_table_rulings import filled, hline, piece, stack, vline

WIDTH, HEIGHT = 612.0, 792.0
COLS = [50.0, 150.0, 250.0, 350.0]
WORDS = [["Name", "Notes", "Owner"], ["Delta", "Echo", "Foxtrot"], ["Hotel", "India", "Juliet"]]


def _page(pieces: Sequence[Piece], rules: Sequence[Rule]) -> PageTables:
    return detect_tables([p.line for p in pieces], WIDTH, HEIGHT, rules)


def _wrapped(top: float, y: float) -> list[Piece]:
    """One row of cells with one, three and one text lines, from `top` (indices from 0)."""
    return [
        piece(0, "Alpha", 58, top, 98, top + 10),
        *stack(1, ["Runs on", "a laptop", "offline"], 158, top),
        piece(4, "Slow", 258, y, 298, y + 10),
    ]


def foot(xs: Sequence[float] = COLS) -> PageTables:
    """A header row and a wrapped row; the vertical lines run on below the text (bottom open)."""
    pieces = [*filled(xs, [100, 130], [["Name", "Notes", "Owner"]]), *_wrapped(140, 140)]
    pieces = [piece(i, p.line.text, p.x0, p.y0, p.x1, p.y1) for i, p in enumerate(pieces)]
    rules = [hline(y, xs[0], xs[-1]) for y in (100, 130)] + [vline(x, 100, 300) for x in xs]
    return _page(pieces, rules)


def head(xs: Sequence[float] = COLS) -> PageTables:
    """A wrapped row, then a row of single lines; the vertical lines start at the top (open)."""
    pieces = [
        *_wrapped(30, 30),
        *filled(xs, [70, 105], [["Hotel", "India", "Juliet"]]),
    ]
    pieces = [piece(i, p.line.text, p.x0, p.y0, p.x1, p.y1) for i, p in enumerate(pieces)]
    rules = [hline(y, xs[0], xs[-1]) for y in (70, 105)] + [vline(x, 20, 105) for x in xs]
    return _page(pieces, rules)


def middle(xs: Sequence[float] = COLS) -> PageTables:
    """A wrapped row and a row of single lines, open at the top and at the bottom."""
    pieces = [*_wrapped(30, 30), *filled(xs, [70, 110], [["Hotel", "India", "Juliet"]])]
    pieces = [piece(i, p.line.text, p.x0, p.y0, p.x1, p.y1) for i, p in enumerate(pieces)]
    rules = [hline(70, xs[0], xs[-1])] + [vline(x, 20, 300) for x in xs]
    return _page(pieces, rules)


def below_the_break(xs: Sequence[float] = COLS) -> PageTables:
    """Three rows of single lines; the vertical lines start at the top (top open)."""
    ys = [40, 80, 110, 140]
    rules = [hline(y, xs[0], xs[-1]) for y in ys[1:]] + [vline(x, ys[0], ys[-1]) for x in xs]
    return _page(filled(xs, ys, WORDS), rules)


def above_the_break(xs: Sequence[float] = COLS) -> PageTables:
    """Three rows of single lines; the vertical lines run on below the text (bottom open)."""
    ys = [100, 130, 160, 190]
    rules = [hline(y, xs[0], xs[-1]) for y in ys] + [vline(x, ys[0], 400) for x in xs]
    return _page(filled(xs, ys, WORDS), rules)


def _tables(page: PageTables) -> list[Table]:
    return [f.table for f in page.found]


# ---- the pages used here read as intended ------------------------------------------------------


def test_the_builders_give_what_the_scenarios_assume() -> None:
    assert [len(p.pending) for p in (foot(), head(), middle())] == [1, 1, 1]
    assert [len(p.found) for p in (foot(), head(), middle())] == [0, 0, 0]
    assert [len(p.pending) for p in (below_the_break(), above_the_break())] == [0, 0]
    assert [t.get("open") for p in (below_the_break(), above_the_break()) for t in _tables(p)] == [
        ["top"],
        ["bottom"],
    ]
    assert [p.pending[0].table.get("open") for p in (foot(), head(), middle())] == [
        ["bottom"],
        ["top"],
        ["top", "bottom"],
    ]


# ---- settle: the spec's scenarios --------------------------------------------------------------


def test_header_and_wrapped_row_at_the_foot_with_three_rows_on_the_next_page() -> None:
    first, second = foot(), below_the_break()
    settle([first, second])
    [table] = _tables(first)
    assert (table["rows"], table["cols"]) == (2, 3)
    assert table.get("open") == ["bottom"] and first.pending == []
    assert [c["text"] for c in table["cells"] if c["row"] == 1] == [
        "Alpha",
        "Runs on a laptop offline",
        "Slow",
    ]
    lines, tables = place_tables(first)
    assert list(tables) == [-1] and tables[-1] is table
    assert len(lines) == 1 and lines[0].group == -1
    assert len(_tables(second)) == 1


def test_the_grid_alone_is_no_table() -> None:
    for pages in ([foot()], [foot(), None], [foot(), PageTables([], [], [])]):
        settle(pages)
        first = pages[0]
        assert first is not None
        assert first.found == [] and len(first.pending) == 1
        lines, tables = place_tables(first)
        assert lines == list(first.lines) and tables == {}


def test_a_grid_at_the_head_of_a_page_is_accepted_from_the_page_before() -> None:
    first, second = above_the_break(), head()
    settle([first, second])
    [table] = _tables(second)
    assert (table["rows"], table["cols"]) == (2, 3) and table.get("open") == ["top"]
    assert second.pending == []


def test_a_pending_grid_takes_no_fragments_until_it_is_settled() -> None:
    page = foot()
    assert len(page.pending) == 1 and page.found == []
    lines, tables = place_tables(page)
    assert lines == list(page.lines) and tables == {}


def test_find_tables_drops_pending_grids_and_equals_place_of_detect() -> None:
    page = foot()
    lines = list(page.lines)
    rules = [hline(y, 50, 350) for y in (100, 130)] + [vline(x, 100, 300) for x in COLS]
    assert find_tables(lines, WIDTH, HEIGHT, rules) == (lines, {})
    closed = [*rules[:2], hline(300, 50, 350), *rules[2:]]
    again = detect_tables(lines, WIDTH, HEIGHT, closed)
    assert find_tables(lines, WIDTH, HEIGHT, closed) == place_tables(again)


# ---- settle: both directions, repeating --------------------------------------------------------


def test_settles_forwards_and_backwards_in_one_run() -> None:
    pages = [foot(), below_the_break(), above_the_break(), head()]
    settle(pages)
    assert [len(p.found) for p in pages if p is not None] == [1, 1, 1, 1]


def test_an_accepted_grid_supports_its_other_neighbour() -> None:
    # The first page is tried before the middle one is accepted, so a second pass is needed.
    pages = [foot(), middle(), below_the_break()]
    settle(pages)
    assert [len(p.found) for p in pages if p is not None] == [1, 1, 1]
    assert [len(p.pending) for p in pages if p is not None] == [0, 0, 0]


def test_the_chain_is_settled_from_the_other_end_too() -> None:
    pages = [above_the_break(), middle(), head()]
    settle(pages)
    assert [len(p.found) for p in pages if p is not None] == [1, 1, 1]


def test_without_a_supporting_end_the_chain_stays_pending() -> None:
    pages = [foot(), middle(), head()]
    settle(pages)
    assert [len(p.found) for p in pages if p is not None] == [0, 0, 0]


# ---- settle: what does not count ---------------------------------------------------------------


def test_a_rotated_page_has_no_neighbours() -> None:
    forwards = [foot(), None, below_the_break()]
    backwards = [above_the_break(), None, head()]
    settle(forwards)
    settle(backwards)
    assert forwards[0] is not None and forwards[0].found == []
    assert backwards[2] is not None and backwards[2].found == []


def test_a_neighbour_with_other_columns_does_not_support() -> None:
    wider = [x + SETTLE_COLUMN_TOLERANCE + 0.5 for x in COLS]
    pages = [foot(), below_the_break(wider)]
    settle(pages)
    assert pages[0].found == []
    close = [x + SETTLE_COLUMN_TOLERANCE for x in COLS]
    pages = [foot(), below_the_break(close)]
    settle(pages)
    assert len(pages[0].found) == 1


def test_a_neighbour_with_another_number_of_columns_does_not_support() -> None:
    pages = [foot(), below_the_break(COLS[:3])]
    settle(pages)
    assert pages[0].found == []


def test_the_neighbour_must_be_the_next_or_previous_page() -> None:
    pages = [foot(), PageTables([], [], []), below_the_break()]
    settle(pages)
    assert pages[0].found == []


def test_a_neighbour_that_is_a_pending_grid_does_not_support() -> None:
    pages = [foot(), head()]
    settle(pages)
    assert [len(p.found) for p in pages] == [0, 0]


# ---- settle: the conditions on made-up records -------------------------------------------------


def _table(xs: Sequence[float], open_: Sequence[Edge], source: str = "rulings") -> Table:
    cols = [[xs[i], xs[i + 1]] for i in range(len(xs) - 1)]
    table: Table = {
        "rows": 2,
        "cols": len(cols),
        "header_rows": 0,
        "columns": [""] * len(cols),
        "col_x": cols,
        "cells": [],
        "source": source,  # pyright: ignore[reportAssignmentType]
    }
    if open_:
        table["open"] = list(open_)
    return table


def _found(
    open_: Sequence[Edge],
    rows: int = 2,
    differing: bool = False,
    xs: Sequence[float] = COLS,
    source: str = "rulings",
    pieces: Sequence[Piece] = (),
) -> Found:
    return Found(list(pieces), _table(xs, open_, source), "", rows, differing)


def _settled(pending: Found, neighbour: Found, *, before: bool = False) -> bool:
    mine, other = PageTables([], [], [pending]), PageTables([], [neighbour], [])
    settle([other, mine] if before else [mine, other])
    return mine.found == [pending]


def test_the_rows_of_both_grids_together_must_reach_the_minimum() -> None:
    assert SETTLE_MIN_ROWS == 3
    assert not _settled(_found(["bottom"], 1, True), _found(["top"], 1))
    assert _settled(_found(["bottom"], 1, True), _found(["top"], 2))
    assert _settled(_found(["bottom"], 2, True), _found(["top"], 1))


def test_some_row_of_one_of_the_two_must_hold_cells_of_unequal_line_counts() -> None:
    assert not _settled(_found(["bottom"], 2), _found(["top"], 3))
    assert _settled(_found(["bottom"], 2), _found(["top"], 3, True))
    assert _settled(_found(["bottom"], 2, True), _found(["top"], 3))


def test_the_open_edges_must_face_each_other() -> None:
    assert _settled(_found(["bottom"], 2, True), _found(["top"], 3))
    assert not _settled(_found(["bottom"], 2, True), _found(["bottom"], 3))
    assert not _settled(_found(["bottom"], 2, True), _found([], 3))
    assert not _settled(_found(["top"], 2, True), _found(["top"], 3))
    assert _settled(_found(["top"], 2, True), _found(["bottom"], 3), before=True)
    assert not _settled(_found(["top"], 2, True), _found(["top"], 3), before=True)
    assert not _settled(_found([], 2, True), _found(["top"], 3))


def test_the_neighbour_must_be_a_ruled_table() -> None:
    assert not _settled(_found(["bottom"], 2, True), _found(["top"], 3, source="geometry"))


def test_a_grid_whose_text_another_table_took_is_dropped() -> None:
    shared = piece(0, "Alpha", 58, 140, 98, 150)
    mine = PageTables(
        [], [_found([], 2, False, pieces=[shared])], [_found(["bottom"], 2, True, pieces=[shared])]
    )
    settle([mine, PageTables([], [_found(["top"], 3)], [])])
    assert len(mine.found) == 1 and mine.pending == []


# ---- drawn pages, read with the reader ---------------------------------------------------------

DRAWN_XS = [60.0, 160.0, 290.0, 400.0]


def test_a_wrapped_remainder_at_the_page_break_in_a_drawn_pdf(tmp_path: Path) -> None:
    first = [Text(66, 116, "Name"), Text(166, 116, "Notes"), Text(296, 116, "Owner")]
    first += [Text(66, 146, "Alpha"), Text(296, 146, "Slow")]
    first += [Text(166, 140 + 12 * i, w) for i, w in enumerate(("Runs on a", "laptop", "offline"))]
    second = [
        Text(x + 6, base, word)
        for base, row in zip((24, 60, 96), [*WORDS[1:], ["Kilo", "Lima", "Mike"]], strict=True)
        for x, word in zip(DRAWN_XS, row, strict=False)
    ]
    across = [(DRAWN_XS[0], y, DRAWN_XS[-1], y) for y in (100, 124)]
    strokes_1 = across + [(x, 100.0, x, 640.0) for x in DRAWN_XS]
    across = [(DRAWN_XS[0], y, DRAWN_XS[-1], y) for y in (36, 72, 108)]
    strokes_2 = across + [(x, 0.0, x, 108.0) for x in DRAWN_XS]
    pdf = make_pdf(tmp_path / "doc.pdf", [first, second], strokes=[strokes_1, strokes_2])
    raws = read_pdf(pdf).pages
    pages = [detect_tables(raw.lines, raw.width, raw.height, raw.rules) for raw in raws]
    assert [len(p.pending) for p in pages] == [1, 0]
    assert [len(p.found) for p in pages] == [0, 1]
    settle(pages)
    [part_1] = _tables(pages[0])
    [part_2] = _tables(pages[1])
    assert (part_1["rows"], part_1["cols"], part_1.get("open")) == (2, 3, ["bottom"])
    assert (part_2["rows"], part_2["cols"], part_2.get("open")) == (3, 3, ["top"])
    lines, tables = place_tables(pages[0])
    assert len(lines) == 1 and list(tables) == [-1]
    alone = detect_tables(raws[0].lines, raws[0].width, raws[0].height, raws[0].rules)
    settle([alone])
    assert alone.found == [] and len(alone.pending) == 1
