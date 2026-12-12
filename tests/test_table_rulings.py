"""Ruled grids: rules R1 to R7 of add-table-rulings (`specs/pdf-indexing`, ruled-grid requirements).

Most tests build `Rule`s and fragments by hand, so each rule is checked alone; the words table of
the spec runs on a PDF drawn with `make_pdf(..., strokes=...)` and read with `read_pdf`, and
asserts what the reader gave before it checks the result. Invented data only.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Sequence
from pathlib import Path

from analyze_document_axi.contracts import Table
from analyze_document_axi.pdf.reader import RawLine, RawPage, Rule, read_pdf
from analyze_document_axi.pdf.table_emit import Found
from analyze_document_axi.pdf.table_rows import Piece
from analyze_document_axi.pdf.table_rulings import (
    LINE_STEP,
    MAX_CROSSING_SHARE,
    MIN_FILLED_SHARE,
    MIN_RULED_COLS,
    MIN_RULED_ROWS,
    MIN_WRAPPED_ROWS,
    SNAP,
    WALL_COVER,
    find_ruled,
)
from helpers import Text, grid_strokes, make_pdf

# ---- builders --------------------------------------------------------------------------------


def piece(index: int, text: str, x0: float, y0: float, x1: float, y1: float) -> Piece:
    return Piece(index, RawLine(text, (x0, y0, x1, y1), "Helvetica", 10.0, False, False, 0))


def hline(y: float, x0: float, x1: float) -> Rule:
    return Rule(x0, y, x1, y)


def vline(x: float, y0: float, y1: float) -> Rule:
    return Rule(x, y0, x, y1)


def lattice(xs: Sequence[float], ys: Sequence[float]) -> list[Rule]:
    """The rules of a full grid."""
    return [hline(y, xs[0], xs[-1]) for y in ys] + [vline(x, ys[0], ys[-1]) for x in xs]


def filled(xs: Sequence[float], ys: Sequence[float], texts: Sequence[Sequence[str]]) -> list[Piece]:
    """One 10 pt fragment per non-empty `texts[r][c]`, centred in its band."""
    out: list[Piece] = []
    for r, row in enumerate(texts):
        mid = (ys[r] + ys[r + 1]) / 2
        for c, text in enumerate(row):
            if text:
                out.append(piece(len(out), text, xs[c] + 8, mid - 5, xs[c] + 48, mid + 5))
    return out


def stack(index: int, lines: Sequence[str], x0: float, top: float) -> list[Piece]:
    """The text lines of one cell, 12 pt apart from `top`."""
    return [
        piece(index + i, text, x0, top + 12 * i, x0 + 60, top + 12 * i + 10)
        for i, text in enumerate(lines)
    ]


def only(found: list[Found]) -> Table:
    assert len(found) == 1
    return found[0].table


def texts_of(table: Table) -> dict[tuple[int, int], str]:
    return {(c["row"], c["col"]): c["text"] for c in table["cells"]}


def assert_block_text(found: Found) -> None:
    """The invariants of every table block: lines, tabs and cell text."""
    table = found.table
    lines = found.text.split("\n")
    assert len(lines) == table["rows"]
    assert all(line.count("\t") == table["cols"] - 1 for line in lines)
    for cell in table["cells"]:
        assert lines[cell["row"]].split("\t")[cell["col"]] == cell["text"]


XS = [50.0, 150.0, 250.0]
YS = [100.0, 130.0, 160.0, 190.0]
TEXTS = [["a1", "b1"], ["a2", "b2"], ["a3", "b3"]]


def base_pieces() -> list[Piece]:
    return filled(XS, YS, TEXTS)


# ---- constants -------------------------------------------------------------------------------


def test_constants_are_the_frozen_ones() -> None:
    assert (SNAP, WALL_COVER, MIN_RULED_ROWS, MIN_RULED_COLS) == (2.0, 0.5, 2, 2)
    assert (MIN_WRAPPED_ROWS, MIN_FILLED_SHARE, MAX_CROSSING_SHARE, LINE_STEP) == (
        3,
        0.5,
        0.05,
        0.5,
    )


# ---- R1 segments, R2 grids, R3 bands ---------------------------------------------------------


def test_base_grid_is_a_table() -> None:
    table = only(find_ruled(base_pieces(), lattice(XS, YS), set()))
    assert (table["rows"], table["cols"], table["header_rows"]) == (3, 2, 0)
    assert table["col_x"] == [[50.0, 150.0], [150.0, 250.0]]


def test_rules_one_point_apart_are_one_line_and_three_points_apart_are_two() -> None:
    pieces = [*base_pieces(), piece(10, "x1", 58, 130.5, 98, 132.5)]
    one = only(find_ruled(pieces, [*lattice(XS, YS), hline(131, 50, 250)], set()))
    two = only(find_ruled(pieces, [*lattice(XS, YS), hline(133, 50, 250)], set()))
    assert one["rows"] == 3  # one line at 130.5: the sliver fragments join the row below it
    assert texts_of(one)[1, 0] == "x1 a2"
    assert two["rows"] == 4  # lines at 130 and 133: the sliver is a row of its own
    assert texts_of(two)[1, 0] == "x1"


def test_a_double_line_gives_no_extra_row() -> None:
    table = only(find_ruled(base_pieces(), [*lattice(XS, YS), hline(133, 50, 250)], set()))
    assert table["rows"] == 3


def test_ranges_two_points_apart_merge_and_three_points_apart_do_not() -> None:
    def rules(gap: float) -> list[Rule]:
        rest = [r for r in lattice(XS, YS) if not (r.y0 == r.y1 == 130)]
        return [*rest, hline(130, 150, 250), hline(130, 50, 74), hline(130, 74 + gap, 101)]

    merged = only(find_ruled(base_pieces(), rules(2), set()))
    apart = only(find_ruled(base_pieces(), rules(3), set()))
    # The merged line covers 51 of the 100 pt under `a1`, so it separates `a1` from `a2`.
    assert len(merged["cells"]) == 6
    assert len(apart["cells"]) == 5
    assert texts_of(apart)[0, 0] == "a1 a2"


def test_a_rule_that_touches_no_rule_of_the_other_direction_is_in_no_grid() -> None:
    stray = [hline(400, 50, 250), vline(300, 100, 190)]
    assert only(find_ruled(base_pieces(), lattice(XS, YS) + stray, set()))["rows"] == 3
    assert find_ruled(base_pieces(), [hline(130, 50, 250), vline(300, 100, 190)], set()) == []


def test_a_line_end_two_points_short_still_touches() -> None:
    rules = lattice(XS, YS)
    rules[0] = hline(100, 52, 248)  # both ends 2 pt short of the vertical lines
    assert only(find_ruled(base_pieces(), rules, set()))["rows"] == 3


def test_a_grid_with_one_column_or_one_row_gives_no_table() -> None:
    one_col = [hline(y, 50, 150) for y in YS] + [vline(50, 100, 190), vline(151, 100, 190)]
    assert find_ruled(filled([50, 150], YS, [["a"], ["b"], ["c"]]), one_col, set()) == []
    one_row = lattice(XS, [100.0, 130.0])
    assert find_ruled(filled(XS, [100, 130], [["a", "b"]]), one_row, set()) == []


def test_vertical_lines_above_the_first_horizontal_line_add_a_row_band() -> None:
    rules = [hline(y, 50, 250) for y in YS] + [vline(x, 70, 190) for x in XS]
    top = piece(10, "t1", 58, 80, 98, 90), piece(11, "t2", 158, 80, 198, 90)
    table = only(find_ruled([*top, *base_pieces()], rules, set()))
    assert table["rows"] == 4
    assert texts_of(table)[0, 0] == "t1" and texts_of(table)[1, 0] == "a1"


def test_a_grid_with_a_fragment_in_taken_gives_no_table() -> None:
    pieces = base_pieces()
    assert find_ruled(pieces, lattice(XS, YS), {3}) == []
    assert len(find_ruled(pieces, lattice(XS, YS), {99})) == 1  # a fragment elsewhere is no bar


def test_two_grids_give_two_tables_in_grid_order_with_sorted_pieces() -> None:
    ys_low = [300.0, 330.0, 360.0, 390.0]
    low = filled(XS, ys_low, TEXTS)
    high = filled(XS, YS, TEXTS)
    pieces = [piece(i, p.line.text, *p.line.bbox) for i, p in enumerate(low + high)]  # low first
    rules = lattice(XS, ys_low) + lattice(XS, YS)
    found = find_ruled(pieces, rules, set())
    assert len(found) == 2
    assert found[0].table["cells"][0]["bbox"][1] < found[1].table["cells"][0]["bbox"][1]
    for f in found:
        assert [p.index for p in f.pieces] == sorted(p.index for p in f.pieces)
    assert {p.index for p in found[0].pieces}.isdisjoint(p.index for p in found[1].pieces)
    assert min(p.index for p in found[0].pieces) == 6  # the upper grid's fragments come second


def test_the_result_is_the_same_on_every_call() -> None:
    first = find_ruled(base_pieces(), lattice(XS, YS), set())
    second = find_ruled(base_pieces(), lattice(XS, YS), set())
    assert [(f.text, f.table) for f in first] == [(f.text, f.table) for f in second]


# ---- the words table of the spec, on a drawn PDF ---------------------------------------------

WORDS_XS = [60.0, 160.0, 290.0, 400.0]
WORDS_YS = [100.0, 124.0, 176.0, 200.0, 224.0]
WORDS_RUNS = [
    Text(66, 116, "Tool"),
    Text(166, 116, "Strength"),
    Text(296, 116, "Weakness"),
    Text(66, 152, "Alpha"),
    Text(166, 146, "Runs on a laptop"),
    Text(166, 158, "without a GPU"),
    Text(296, 140, "Slow on large"),
    Text(296, 152, "inputs and needs"),
    Text(296, 164, "a lot of memory"),
    Text(66, 192, "Beta"),
    Text(166, 192, "Needs a server"),
    Text(296, 192, "Costs more"),
    Text(66, 216, "Gamma"),
    Text(166, 216, "Works offline"),
    Text(296, 216, "Small models"),
]
WORDS_FRAGMENTS = 15
WORDS_RULES = 9


def words_page(tmp_path: Path) -> RawPage:
    pdf = make_pdf(tmp_path / "words.pdf", [WORDS_RUNS], strokes=[grid_strokes(WORDS_XS, WORDS_YS)])
    page = read_pdf(pdf).pages[0]
    assert len(page.lines) == WORDS_FRAGMENTS and len(page.rules) == WORDS_RULES
    return page


def pieces_of(page: RawPage) -> list[Piece]:
    return [Piece(i, ln) for i, ln in enumerate(page.lines) if ln.text.strip()]


def test_table_of_words_with_wrapped_cells(tmp_path: Path) -> None:
    page = words_page(tmp_path)
    pieces = pieces_of(page)
    found = find_ruled(pieces, page.rules, set())
    table = only(found)
    assert (table["rows"], table["cols"]) == (4, 3)
    assert table["source"] == "rulings"
    assert table["col_x"] == [[60.0, 160.0], [160.0, 290.0], [290.0, 400.0]]
    texts = texts_of(table)
    assert texts[1, 0] == "Alpha"
    assert texts[1, 1] == "Runs on a laptop without a GPU"
    assert texts[1, 2] == "Slow on large inputs and needs a lot of memory"
    assert len(table["cells"]) == 12 and all(c["span"] == 1 for c in table["cells"])
    assert_block_text(found[0])
    assert found[0].text.split("\n")[1].split("\t")[1] == "Runs on a laptop without a GPU"
    assert [p.index for p in found[0].pieces] == list(range(WORDS_FRAGMENTS))


def test_cell_boxes_are_the_union_of_their_fragment_boxes(tmp_path: Path) -> None:
    page = words_page(tmp_path)
    table = only(find_ruled(pieces_of(page), page.rules, set()))
    wrapped = next(c for c in table["cells"] if (c["row"], c["col"]) == (1, 1))
    two = [ln.bbox for ln in page.lines if ln.text in ("Runs on a laptop", "without a GPU")]
    expected = [
        round(min(b[0] for b in two), 1),
        round(min(b[1] for b in two), 1),
        round(max(b[2] for b in two), 1),
        round(max(b[3] for b in two), 1),
    ]
    assert wrapped["bbox"] == expected


def test_words_table_has_no_header_row_and_empty_column_names(tmp_path: Path) -> None:
    page = words_page(tmp_path)
    table = only(find_ruled(pieces_of(page), page.rules, set()))
    assert table["header_rows"] == 0
    assert table["columns"] == ["", "", ""]
    assert (texts_of(table)[0, 0], texts_of(table)[0, 1], texts_of(table)[0, 2]) == (
        "Tool",
        "Strength",
        "Weakness",
    )


# ---- R4 walls: spans, owners, crossing -------------------------------------------------------

XS3 = [50.0, 150.0, 250.0, 350.0]
TEXTS3 = [["Tool", "Strength", ""], ["a1", "b1", "c1"], ["a2", "b2", "c2"]]


def test_heading_over_two_columns_has_span_two() -> None:
    rules = [hline(y, 50, 350) for y in YS]
    rules += [vline(50, 100, 190), vline(150, 100, 190), vline(250, 130, 190), vline(350, 100, 190)]
    found = find_ruled(filled(XS3, YS, TEXTS3), rules, set())
    table = only(found)
    strength = next(c for c in table["cells"] if c["text"] == "Strength")
    assert (strength["row"], strength["col"], strength["span"]) == (0, 1, 2)
    assert found[0].text.split("\n")[0] == "Tool\tStrength\t"
    assert all(c["span"] == 1 for c in table["cells"] if c is not strength)
    assert_block_text(found[0])


def test_label_beside_two_rows_is_a_cell_of_the_upper_row() -> None:
    rules = [hline(100, 50, 350), hline(190, 50, 350), hline(160, 50, 350), hline(130, 150, 350)]
    rules += [vline(x, 100, 190) for x in XS3]
    pieces = filled(XS3, YS, [["", "b1", "c1"], ["", "b2", "c2"], ["a3", "b3", "c3"]])
    pieces.append(piece(len(pieces), "Beta", 58, 125, 98, 135))  # centred on the missing line
    table = only(find_ruled(pieces, rules, set()))
    texts = texts_of(table)
    assert texts[0, 0] == "Beta"
    assert (1, 0) not in texts
    assert texts[2, 0] == "a3" and texts[1, 1] == "b2"


def crossing_grid(rows: int, crossing: int) -> tuple[list[Piece], list[Rule]]:
    """`rows` rows of three cells; `crossing` of them hold one fragment across the first wall."""
    ys = [100.0 + 30 * r for r in range(rows + 1)]
    pieces: list[Piece] = []
    for r in range(rows):
        mid = ys[r] + 15
        if r < crossing:
            pieces.append(piece(len(pieces), f"w{r} spills over", 80, mid - 5, 200, mid + 5))
        else:
            pieces.append(piece(len(pieces), f"a{r}", 58, mid - 5, 98, mid + 5))
            pieces.append(piece(len(pieces), f"b{r}", 158, mid - 5, 198, mid + 5))
        pieces.append(piece(len(pieces), f"c{r}", 258, mid - 5, 298, mid + 5))
    return pieces, lattice(XS3, ys)


def test_one_crossing_fragment_in_thirty_is_accepted_and_lands_in_the_cell_of_its_centre() -> None:
    pieces, rules = crossing_grid(11, 1)  # 10 rows of 3 fragments and one row of 2: 32
    assert len(pieces) == 32 and 1 / len(pieces) <= MAX_CROSSING_SHARE
    table = only(find_ruled(pieces, rules, set()))
    assert texts_of(table)[0, 0] == "w0 spills over"  # middle 140 is in the first column
    assert (0, 1) not in texts_of(table)


def test_one_crossing_fragment_in_twenty_is_accepted() -> None:
    pieces, rules = crossing_grid(7, 1)
    assert len(pieces) == 20
    assert len(find_ruled(pieces, rules, set())) == 1


def test_two_crossing_fragments_in_thirty_refuse_the_grid() -> None:
    pieces, rules = crossing_grid(11, 2)
    assert len(pieces) == 31 and 2 / len(pieces) > MAX_CROSSING_SHARE  # two rows of 2: 31
    assert find_ruled(pieces, rules, set()) == []


def test_a_row_with_text_needs_a_line_on_the_left_and_on_the_right() -> None:
    open_left = [hline(y, 50, 250) for y in YS] + [vline(150, 100, 190), vline(250, 100, 190)]
    open_left.append(vline(50, 100, 160))  # the third row has no left side
    assert find_ruled(base_pieces(), open_left, set()) == []
    assert len(find_ruled(base_pieces()[:4], open_left, set())) == 1  # without that row: a table


def test_a_vertically_centred_label_in_a_tall_band_is_one_cell_of_its_row() -> None:
    ys = [100.0, 130.0, 190.0, 220.0]
    rules = lattice(XS, ys)
    pieces = [piece(0, "Name", 58, 110, 98, 120), piece(1, "Notes", 158, 110, 198, 120)]
    pieces.append(piece(2, "Label", 58, 155, 98, 165))  # centre 160 of the band 130..190
    pieces += stack(3, ["first line", "second line", "third line"], 158, 140)
    pieces += [piece(6, "Other", 58, 200, 98, 210), piece(7, "Last", 158, 200, 198, 210)]
    found = find_ruled(pieces, rules, set())
    table = only(found)
    assert (table["rows"], table["cols"]) == (3, 2)
    assert texts_of(table)[1, 0] == "Label"
    assert texts_of(table)[1, 1] == "first line second line third line"
    assert_block_text(found[0])


# ---- R5 accept -------------------------------------------------------------------------------


def test_a_grid_with_most_cells_empty_is_refused() -> None:
    xs = [50.0 + 20 * i for i in range(7)]
    ys = [100.0 + 20 * i for i in range(7)]
    pieces = [piece(0, "a", 52, 105, 66, 115), piece(1, "b", 72, 125, 86, 135)]
    assert find_ruled(pieces, lattice(xs, ys), set()) == []


def test_two_rows_of_one_line_each_are_a_table() -> None:
    xs, ys = [50.0, 150.0, 250.0, 350.0], [100.0, 130.0, 160.0]
    table = only(
        find_ruled(filled(xs, ys, [["a", "b", "c"], ["d", "e", "f"]]), lattice(xs, ys), set())
    )
    assert (table["rows"], table["cols"]) == (2, 3)


def test_wrapped_cells_need_three_rows_and_unequal_line_counts() -> None:
    def build(rows: int, counts: Sequence[Sequence[int]]) -> tuple[list[Piece], list[Rule]]:
        ys = [100.0 + 60 * r for r in range(rows + 1)]
        pieces: list[Piece] = []
        for r in range(rows):
            for c in range(2):
                lines = [f"w{r}{c}{i}" for i in range(counts[r][c])]
                pieces += stack(len(pieces), lines, XS[c] + 8, ys[r] + 6)
        return pieces, lattice(XS, ys)

    assert len(find_ruled(*build(3, [[1, 2], [2, 1], [1, 1]]), set())) == 1  # three rows, unequal
    assert find_ruled(*build(2, [[1, 2], [2, 1]]), set()) == []  # only two rows
    assert find_ruled(*build(3, [[2, 2], [2, 2], [2, 2]]), set()) == []  # equal everywhere


# ---- R7 header rows --------------------------------------------------------------------------


def test_wrapped_text_and_a_column_of_prices_give_one_header_row() -> None:
    xs = [40.0, 140.0, 240.0, 340.0, 420.0]
    ys = [100.0, 124.0, 180.0, 236.0, 292.0]
    rules = lattice(xs, ys)
    pieces = [
        piece(i, t, xs[i] + 8, 108, xs[i] + 60, 118)
        for i, t in enumerate(["Tool", "What it does", "Limits", "Price"])
    ]
    body = [
        (
            "Alpha",
            ["Runs on a", "laptop"],
            ["Needs a recent", "driver and a", "fair share of RAM"],
            "12,50",
        ),
        ("Beta", ["Hosts models", "for a team"], ["Slow on", "large inputs"], "8,00"),
        ("Gamma", ["Reads", "PDF pages"], ["Misses some", "scans"], "20,00"),
    ]
    for r, (name, what, limits, price) in enumerate(body):
        top = ys[r + 1] + 6
        pieces += stack(len(pieces), [name], xs[0] + 8, top)
        pieces += stack(len(pieces), what, xs[1] + 8, top)
        pieces += stack(len(pieces), limits, xs[2] + 8, top)
        pieces += stack(len(pieces), [price], xs[3] + 8, top)
    found = find_ruled(pieces, rules, set())
    table = only(found)
    assert (table["rows"], table["cols"], table["header_rows"]) == (4, 4, 1)
    assert table["columns"] == ["Tool", "What it does", "Limits", "Price"]
    assert texts_of(table)[1, 2] == "Needs a recent driver and a fair share of RAM"
    assert_block_text(found[0])


def test_a_first_row_with_a_number_is_data_not_a_header() -> None:
    xs, ys = [50.0, 150.0, 250.0], [100.0, 130.0, 160.0, 190.0]
    texts = [["Tool", "2024"], ["Alpha", "12,50"], ["Beta", "8,00"]]
    table = only(find_ruled(filled(xs, ys, texts), lattice(xs, ys), set()))
    assert table["header_rows"] == 0 and table["columns"] == ["", ""]


def test_header_names_join_the_cells_that_cover_a_column() -> None:
    xs, ys = XS3, [100.0, 130.0, 160.0, 190.0, 220.0]
    rules = [hline(y, 50, 350) for y in ys]
    rules += [vline(50, 100, 220), vline(150, 100, 220), vline(250, 130, 220), vline(350, 100, 220)]
    texts = [
        ["Tool", "Cost", ""],
        ["", "Low", "High"],
        ["Alpha", "1,5", "20,0"],
        ["Beta", "2,5", "30,0"],
    ]
    table = only(find_ruled(filled(xs, ys, texts), rules, set()))
    assert table["header_rows"] == 2
    assert table["columns"] == ["Tool", "Cost Low", "Cost High"]
