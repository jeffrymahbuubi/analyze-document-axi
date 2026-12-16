"""Open edges (rule O) and pending grids (rule P) of link-tables-across-pages.

Rule O marks the edges of a ruled table that no line closes, or whose line lies beyond all text of
the page by more than 1.5 text heights; rule P hands back a grid that only the wrapped-row test of
R5 refuses, when it has an open edge. Hand-built rules and fragments; invented data only.
"""

from collections.abc import Sequence

from analyze_document_axi.contracts import Edge
from analyze_document_axi.pdf.reader import Rule
from analyze_document_axi.pdf.table_emit import Found
from analyze_document_axi.pdf.table_rows import Piece
from analyze_document_axi.pdf.table_rulings import OPEN_EDGE_GAP, find_ruled
from test_table_rulings import (
    XS,
    YS,
    base_pieces,
    filled,
    hline,
    lattice,
    only,
    piece,
    stack,
    vline,
)

# The base grid: lines at y 100..190, text from y 110 to y 180, every fragment 10 pt high, so
# "beyond the text" means more than 15 pt: above y 95 or below y 195.


def _frame(top: float, bottom: float, lines: Sequence[float]) -> list[Rule]:
    """Vertical lines from `top` to `bottom` and a horizontal line at each of `lines`."""
    return [hline(y, XS[0], XS[-1]) for y in lines] + [vline(x, top, bottom) for x in XS]


def _opened(rules: Sequence[Rule], pieces: Sequence[Piece] | None = None) -> list[Edge] | None:
    table = only(find_ruled(pieces if pieces is not None else base_pieces(), rules, set()))
    return table.get("open")


def test_constant() -> None:
    assert OPEN_EDGE_GAP == 1.5


# ---- rule O ------------------------------------------------------------------------------------


def test_a_grid_closed_by_lines_has_no_open_key() -> None:
    table = only(find_ruled(base_pieces(), lattice(XS, YS), set()))
    assert "open" not in table


def test_no_line_at_the_top() -> None:
    assert _opened(_frame(100, 190, [130, 160, 190])) == ["top"]


def test_no_line_at_the_bottom() -> None:
    assert _opened(_frame(100, 190, [100, 130, 160])) == ["bottom"]


def test_both_edges_open_are_listed_top_first() -> None:
    assert _opened(_frame(100, 190, [130, 160])) == ["top", "bottom"]


def test_a_closing_line_in_the_page_margin_is_open() -> None:
    # The vertical lines and a closing line run 70 pt below the last text (it ends at y 180).
    assert _opened(lattice(XS, [100, 130, 160, 250])) == ["bottom"]


def test_a_closing_line_above_the_page_margin_is_open() -> None:
    assert _opened(lattice(XS, [20, 100, 130, 160, 190])) == ["top"]


def test_a_closing_line_close_to_the_text_is_closed() -> None:
    # 195 is exactly 1.5 text heights below the last text: not beyond it. 196 is.
    assert _opened(lattice(XS, [100, 130, 160, 195])) is None
    assert _opened(lattice(XS, [100, 130, 160, 196])) == ["bottom"]


def test_the_top_line_is_measured_against_the_first_text_the_same_way() -> None:
    # The first text starts at y 110: a line at 95 is 1.5 text heights above it, 94 is beyond.
    assert _opened(lattice(XS, [95, 130, 160, 190])) is None
    assert _opened(lattice(XS, [94, 130, 160, 190])) == ["top"]


def test_the_gap_is_measured_in_text_heights() -> None:
    tall = [piece(i, p.line.text, p.x0, p.y0, p.x1, p.y0 + 20) for i, p in enumerate(base_pieces())]
    # Rows are 30 pt apart, so the fragments are 20 pt high, the gap 30 pt: the last text ends at
    # 190, a line at 215 is within the gap and one at 221 is beyond it.
    assert _opened(lattice(XS, [100, 130, 160, 215]), tall) is None
    assert _opened(lattice(XS, [100, 130, 160, 221]), tall) == ["bottom"]


def test_text_of_the_whole_page_counts_not_only_the_text_in_the_grid() -> None:
    rules = lattice(XS, [100, 130, 160, 250])
    below = [*base_pieces(), piece(20, "page foot", 60, 290, 140, 300)]
    assert _opened(rules, base_pieces()) == ["bottom"]
    assert _opened(rules, below) is None
    above = [*base_pieces(), piece(20, "heading", 60, 20, 140, 30)]
    assert _opened(lattice(XS, [60, 100, 130, 160, 190]), above) is None


def test_open_edges_do_not_change_the_cells() -> None:
    closed = only(find_ruled(base_pieces(), lattice(XS, YS), set()))
    opened = only(find_ruled(base_pieces(), _frame(100, 190, [130, 160]), set()))
    assert {k: v for k, v in opened.items() if k != "open"} == closed


def test_a_found_grid_counts_its_rows_with_text() -> None:
    found = find_ruled(base_pieces(), lattice(XS, YS), set())
    assert [(f.rows_with_text, f.differing) for f in found] == [(3, False)]


def test_differing_is_true_when_a_row_has_cells_of_unequal_line_counts() -> None:
    ys = [100.0, 130.0, 160.0, 250.0]
    pieces = [
        *filled(XS, ys, [["a1", "b1"], ["a2", "b2"], []]),
        piece(6, "a3", 58, 170, 98, 180),
        *stack(7, ["b3", "b3 two", "b3 three"], 158, 170),
    ]
    found = find_ruled(pieces, lattice(XS, ys), set())
    assert [(f.rows_with_text, f.differing) for f in found] == [(3, True)]


# ---- rule P ------------------------------------------------------------------------------------

WXS = [50.0, 150.0, 250.0, 350.0]


def _wrapped(bottom_line: float | None, bottom: float = 300.0) -> tuple[list[Piece], list[Rule]]:
    """A header row and one row whose cells hold one, three and one text lines (invented)."""
    pieces = [
        *filled(WXS, [100, 130], [["Name", "Notes", "Owner"]]),
        piece(3, "Alpha", 58, 140, 98, 150),
        *stack(4, ["Runs on", "a laptop", "offline"], 158, 140),
        piece(7, "Slow", 258, 140, 298, 150),
    ]
    lines = [100.0, 130.0] + ([] if bottom_line is None else [bottom_line])
    top = 100.0
    end = bottom if bottom_line is None else bottom_line
    return pieces, [hline(y, WXS[0], WXS[-1]) for y in lines] + [vline(x, top, end) for x in WXS]


def _pending(pieces: Sequence[Piece], rules: Sequence[Rule]) -> tuple[list[Found], list[Found]]:
    pending: list[Found] = []
    return find_ruled(pieces, rules, set(), pending), pending


def test_header_and_wrapped_row_with_an_open_bottom_is_pending() -> None:
    pieces, rules = _wrapped(None)
    found, pending = _pending(pieces, rules)
    assert found == []
    [grid] = pending
    assert (grid.table["rows"], grid.table["cols"]) == (2, 3)
    assert grid.table.get("open") == ["bottom"]
    assert (grid.rows_with_text, grid.differing) == (2, True)
    assert grid.table["source"] == "rulings"


def test_pending_needs_an_open_edge() -> None:
    pieces, rules = _wrapped(180.0)  # the closing line lies 6 pt below the last text
    assert _pending(pieces, rules) == ([], [])


def test_a_closing_line_beyond_the_text_makes_the_grid_pending() -> None:
    pieces, rules = _wrapped(190.0)  # the last text ends at y 174: 190 is beyond 174 + 15
    found, pending = _pending(pieces, rules)
    assert found == [] and len(pending) == 1


def test_without_a_pending_list_the_grid_is_refused_as_before() -> None:
    pieces, rules = _wrapped(None)
    assert find_ruled(pieces, rules, set()) == []


def test_an_accepted_grid_is_never_pending() -> None:
    found, pending = _pending(base_pieces(), _frame(100, 190, [130, 160]))
    assert len(found) == 1 and pending == []


def test_a_grid_refused_for_another_reason_is_not_pending() -> None:
    # A grid of one column: R3 refuses it before the wrapped-row test is reached.
    pieces = [
        *stack(0, ["First", "Second"], 58, 110),
        *stack(2, ["Third", "Fourth"], 58, 150),
    ]
    rules = [hline(100, 50, 150), hline(140, 50, 150), vline(50, 100, 300), vline(150, 100, 300)]
    assert _pending(pieces, rules) == ([], [])
