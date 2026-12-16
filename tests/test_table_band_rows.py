"""Rule R8 of add-word-table-rules: a band of a ruled grid that holds several rows.

The scenarios of "Bands that may hold several rows" and the refusals of rule R8: two lines per
cell, unequal line counts, lines not side by side, no free break, one cell alone, a span in the
band or reaching down from it. Hand-built fragments (10 pt high, 10 pt font) and rules, so every
width and offset is exact; a grid that splits is always set against the same grid that does not.
Invented data only.
"""

from collections import Counter
from collections.abc import Mapping, Sequence

from analyze_document_axi.pdf.reader import Rule
from analyze_document_axi.pdf.table_emit import Found
from analyze_document_axi.pdf.table_rows import Piece
from analyze_document_axi.pdf.table_rulings import MIN_BAND_LINES, find_ruled
from test_table_rulings import hline, lattice, only, piece, texts_of, vline

XS = [50.0, 170.0, 290.0, 410.0]  # three columns 120 wide; the text starts 8 pt inside a wall
Band = Sequence[Sequence[str] | None]  # per column: its text lines, or None for no text

HEAD: Band = (("Tool",), ("Strength",), ("Weakness",))
PLAIN: Band = (("Omega",), ("Sigma",), ("Theta",))
FOUR = ("Alpha", "Beta", "Gamma", "Delta")


def layout(
    bands: Sequence[Band],
    width: float = 40.0,
    drop: Mapping[tuple[int, int], float] | None = None,
) -> tuple[list[Piece], list[float]]:
    """One fragment per text line, 12 pt apart; `drop[r, c]` moves the lines of one cell down."""
    drop = drop or {}
    pieces: list[Piece] = []
    ys = [100.0]
    for r, band in enumerate(bands):
        for c, texts in enumerate(band):
            for i, text in enumerate(texts or ()):
                top = ys[r] + 8 + 12 * i + drop.get((r, c), 0.0)
                pieces.append(piece(len(pieces), text, XS[c] + 8, top, XS[c] + 8 + width, top + 10))
        ys.append(ys[r] + max(30.0, 24 + 12 * max(len(t or ()) for t in band)))
    return pieces, ys


def run(
    bands: Sequence[Band], width: float = 40.0, rules: Sequence[Rule] | None = None
) -> list[Found]:
    pieces, ys = layout(bands, width)
    return find_ruled(pieces, rules if rules is not None else lattice(XS, ys), set())


def each_fragment_once(found: Found, bands: Sequence[Band]) -> None:
    """Every fragment is in the table, and its text is in exactly one cell."""
    words = Counter(w for band in bands for texts in band for t in texts or () for w in t.split())
    in_cells = Counter(w for c in found.table["cells"] for w in c["text"].split())
    assert in_cells == words
    assert sorted(p.index for p in found.pieces) == list(range(len(found.pieces)))


# ---- the scenarios ---------------------------------------------------------------------------


def test_constant() -> None:
    assert MIN_BAND_LINES == 3


def test_rows_without_lines_between_them() -> None:
    bands = [HEAD, (FOUR, FOUR, FOUR)]
    found = only(run(bands))
    assert (found["rows"], found["cols"], found["header_rows"]) == (5, 3, 0)
    texts = texts_of(found)
    for r, word in enumerate(("Alpha", "Beta", "Gamma", "Delta"), start=1):
        assert [texts[r, c] for c in range(3)] == [word] * 3
    assert [texts[0, c] for c in range(3)] == ["Tool", "Strength", "Weakness"]
    assert all(c["span"] == 1 for c in found["cells"])
    assert found["col_x"] == [[50.0, 170.0], [170.0, 290.0], [290.0, 410.0]]


def test_every_fragment_lands_in_one_cell() -> None:
    bands = [HEAD, (FOUR, FOUR[::-1], FOUR), PLAIN]
    [found] = run(bands)
    each_fragment_once(found, bands)
    assert (found.table["rows"], len(found.pieces)) == (6, 3 + 12 + 3)
    assert found.text.split("\n")[2] == "Beta\tGamma\tBeta"


def test_header_on_two_lines_above_unruled_rows() -> None:
    seven = ("Alpha", "Beta", "Gamma", "Delta", "Eta", "Zeta", "Theta")
    bands: list[Band] = [(("Order of", "growth"), ("Name",), None), (seven, seven, None)]
    pieces, ys = layout(bands)
    rules = [hline(y, XS[0], XS[2]) for y in ys] + [vline(x, ys[0], ys[-1]) for x in XS[:3]]
    [found] = find_ruled(pieces, rules, set())
    table = found.table
    assert (table["rows"], table["cols"]) == (8, 2)
    assert texts_of(table)[0, 0] == "Order of growth" and texts_of(table)[0, 1] == "Name"
    assert [texts_of(table)[r, 1] for r in range(1, 8)] == list(seven)
    assert (found.rows_with_text, found.differing) == (8, True)
    each_fragment_once(found, bands)


def test_wrapped_text_of_the_same_length_is_one_row() -> None:
    sentence = ("Runs well on a", "laptop for most", "small jobs here")
    other = ("Slow on large", "inputs and many", "long documents")
    bands: list[Band] = [HEAD, (("Alpha",), sentence, other), (("Beta",), ("Sigma", "Gamma"), None)]
    pieces, ys = layout(bands, width=80.0)
    [found] = find_ruled(pieces, lattice(XS, ys), set())
    assert found.table["rows"] == 3  # header, the wrapped band as one row, the last row
    assert texts_of(found.table)[1, 1] == "Runs well on a laptop for most small jobs here"
    assert found.differing


def test_two_rows_of_one_line_each_keep_their_result() -> None:
    table = only(run([HEAD, PLAIN]))
    assert (table["rows"], table["cols"]) == (2, 3)


# ---- a split band counts as its rows ---------------------------------------------------------


def test_a_split_band_beside_a_wrapped_band_gives_the_grid_its_third_row() -> None:
    wrapped: Band = (("Alpha", "Beta"), ("Sigma",), None)
    split: Band = (("Alpha", "Beta", "Gamma"), ("Omega", "Sigma", "Theta"), None)
    assert run([HEAD, wrapped]) == []  # two rows with a wrapped cell
    [found] = run([HEAD, wrapped, split])
    assert found.table["rows"] == 1 + 1 + 3
    assert (found.rows_with_text, found.differing) == (5, True)
    assert texts_of(found.table)[1, 0] == "Alpha Beta"  # the wrapped band stays one row


def test_open_edge_and_counts_after_a_split() -> None:
    pieces, ys = layout([HEAD, (FOUR, FOUR, FOUR)])
    rules = lattice(XS, [*ys[:-1], ys[-1] + 30])  # the last line lies 30 pt below the last text
    [found] = find_ruled(pieces, rules, set())
    assert found.table.get("open") == ["bottom"]
    assert (found.rows_with_text, found.differing) == (5, False)
    [closed] = find_ruled(pieces, lattice(XS, [*ys[:-1], ys[-1] - 10]), set())
    assert "open" not in closed.table


def test_a_grid_without_a_split_band_gives_a_pending_grid_as_before() -> None:
    bands: list[Band] = [HEAD, (("Alpha", "Beta"), ("Sigma",), None)]
    pieces, ys = layout(bands)
    pending: list[Found] = []
    rules = lattice(XS, [*ys[:-1], ys[-1] + 30])
    assert find_ruled(pieces, rules, set(), pending) == []
    [grid] = pending
    assert (grid.rows_with_text, grid.differing) == (2, True)
    assert grid.table.get("open") == ["bottom"]


# ---- refusals: the band stays one row --------------------------------------------------------


def test_two_lines_per_cell_stay_one_row() -> None:
    two = (("Alpha", "Beta"),) * 3
    assert run([HEAD, two, PLAIN]) == []
    three = (("Alpha", "Beta", "Gamma"),) * 3
    assert only(run([HEAD, three, PLAIN]))["rows"] == 1 + 3 + 1


def test_unequal_line_counts_stay_one_row() -> None:
    bands: list[Band] = [HEAD, (FOUR, FOUR[:3], FOUR[:3]), PLAIN]
    table = only(run(bands))
    assert table["rows"] == 3  # not 1 + 4 + 1: the cells hold 4, 3 and 3 lines
    assert texts_of(table)[1, 0] == "Alpha Beta Gamma Delta"
    assert texts_of(table)[1, 1] == "Alpha Beta Gamma"


def test_one_cell_alone_stays_one_row() -> None:
    assert run([HEAD, (FOUR, None, None), PLAIN]) == []
    assert only(run([HEAD, (FOUR, FOUR, None), PLAIN]))["rows"] == 1 + 4 + 1


def test_lines_not_side_by_side_stay_one_row() -> None:
    def rows(offset: float) -> list[Found]:
        pieces, ys = layout([HEAD, (FOUR, FOUR, FOUR), PLAIN], drop={(1, 1): offset})
        return find_ruled(pieces, lattice(XS, ys), set())

    assert only(rows(0.0))["rows"] == 6
    assert only(rows(5.0))["rows"] == 6  # half the text height is still one line
    assert rows(5.5) == []  # the lines of the second cell lie between those of the first


def test_no_free_break_stays_one_row() -> None:
    def rows(width: float) -> list[Found]:
        return run([HEAD, (FOUR[:3], FOUR[:3], FOUR[:3]), PLAIN], width=width)

    # 104 pt of room, 5 pt of margin, a space of 2.5 pt: two words of 48.25 pt just fit.
    assert only(rows(48.25))["rows"] == 5
    assert rows(48.5) == []


def test_one_free_break_of_a_cell_is_enough() -> None:
    pieces, ys = layout([HEAD, (FOUR[:3], FOUR[:3], FOUR[:3]), PLAIN], width=60.0)
    assert find_ruled(pieces, lattice(XS, ys), set()) == []  # 60 + 2.5 + 60 do not fit in 99
    shorter = [
        piece(p.index, p.line.text, p.x0, p.y0, p.x1 - 30 if p.line.text == "Gamma" else p.x1, p.y1)
        for p in pieces
    ]
    assert only(find_ruled(shorter, lattice(XS, ys), set()))["rows"] == 5  # Beta + Gamma: 90.5


# ---- refusals: spans -------------------------------------------------------------------------

BODY: Sequence[Band] = [HEAD, (FOUR, FOUR, None), PLAIN]


def _plain_rules(ys: Sequence[float]) -> list[Rule]:
    return lattice(XS, ys)


def test_a_cell_spanning_columns_in_the_band_blocks_the_split() -> None:
    pieces, ys = layout(BODY)
    assert only(find_ruled(pieces, _plain_rules(ys), set()))["rows"] == 6
    rules = [hline(y, XS[0], XS[3]) for y in ys] + [
        vline(x, ys[0], ys[-1]) for x in XS[:2] + XS[3:]
    ]
    rules += [vline(XS[2], ys[0], ys[1]), vline(XS[2], ys[2], ys[3])]  # no line inside the band
    assert find_ruled(pieces, rules, set()) == []


def test_a_cell_reaching_down_from_the_band_blocks_the_split() -> None:
    bands: list[Band] = [HEAD, (FOUR, FOUR, None), (None, ("Sigma",), ("Theta",))]
    pieces, ys = layout(bands)
    assert only(find_ruled(pieces, _plain_rules(ys), set()))["rows"] == 6
    rules = [hline(y, XS[0], XS[3]) for y in (ys[0], ys[1], ys[3])]
    rules += [hline(ys[2], XS[1], XS[3])] + [vline(x, ys[0], ys[-1]) for x in XS]
    assert find_ruled(pieces, rules, set()) == []  # the first cell of the band has no floor


def test_a_span_in_a_later_band_does_not_block_the_split() -> None:
    bands: list[Band] = [HEAD, (FOUR, FOUR, None), (("Omega",), ("Sigma",), None)]
    pieces, ys = layout(bands)
    rules = [hline(y, XS[0], XS[3]) for y in ys] + [
        vline(x, ys[0], ys[-1]) for x in XS[:2] + XS[3:]
    ]
    rules += [vline(XS[2], ys[0], ys[2])]  # the last band has no line between columns 2 and 3
    [found] = find_ruled(pieces, rules, set())
    assert found.table["rows"] == 6
    assert found.table["cells"][-1]["span"] == 2
