"""Table detection of `pdf/tables.py` on hand-built `RawLine`s and on the statement fixture.

The rules T1-T12 are in `openspec/changes/add-table-blocks/design.md`. Hand-built fragments are
10 pt high unless a test says otherwise; the page is 600 x 800 pt, so the margin band is 96 pt.
"""

# pyright: reportPrivateUsage=false, reportUnknownMemberType=false

from collections.abc import Sequence
from pathlib import Path

import pytest

from analyze_document_axi.contracts import Table
from analyze_document_axi.pdf.reader import RawLine, read_pdf
from analyze_document_axi.pdf.tables import (
    ABSORB_OVERLAP,
    EDGE_TOLERANCE,
    MARGIN_BAND,
    MAX_BRIDGE_ROWS,
    MAX_HEADER_ROWS,
    MAX_ROW_GAP,
    MIN_FULL_ROWS,
    ROW_CENTRE_TOL,
    _build_rows,
    _Piece,
    find_tables,
)
from helpers import STATEMENT_SIZE, make_pdf, statement_pages

PAGE_W = 600.0
PAGE_H = 800.0
XS = (40.0, 150.0, 260.0, 370.0)
DATA = (
    ("Alpha", "1,5", "20,0", "300"),
    ("Beta", "2,5", "30,0", "400"),
    ("Gamma", "3,5", "40,0", "500"),
    ("Delta", "4,5", "50,0", "600"),
)


def frag(
    text: str,
    x0: float,
    y0: float,
    *,
    x1: float | None = None,
    height: float = 10.0,
    group: int = 0,
    mono: bool = False,
    font: str = "Helvetica",
    bold: bool = False,
) -> RawLine:
    right = x0 + 6 * len(text) if x1 is None else x1
    return RawLine(text, (x0, y0, right, y0 + height), font, 10.0, bold, mono, group)


def row(
    cells: Sequence[str],
    y0: float,
    *,
    xs: Sequence[float] = XS,
    group: int = 0,
    mono: bool = False,
) -> list[RawLine]:
    """One fragment per non-empty cell, each 50 pt wide."""
    return [
        frag(text, x, y0, x1=x + 50, group=group, mono=mono)
        for text, x in zip(cells, xs, strict=False)
        if text
    ]


def grid(
    rows: Sequence[Sequence[str]], *, y0: float = 200.0, dy: float = 14.0, mono: bool = False
) -> list[RawLine]:
    """Rows drawn one after the other, each as a text-layer block of its own."""
    return [
        ln for i, cells in enumerate(rows) for ln in row(cells, y0 + dy * i, group=i, mono=mono)
    ]


def tables(lines: Sequence[RawLine]) -> list[Table]:
    return list(find_tables(lines, PAGE_W, PAGE_H)[1].values())


def table_lines(lines: Sequence[RawLine]) -> list[str]:
    """The rows of the only table, as printed by its marker line."""
    out, found = find_tables(lines, PAGE_W, PAGE_H)
    assert len(found) == 1
    return next(ln.text for ln in out if ln.group < 0).split("\n")


def rows_of(lines: Sequence[RawLine], split: float | None = None) -> list[list[str]]:
    pieces = [_Piece(i, ln) for i, ln in enumerate(lines)]
    return [[p.line.text for p in r.pieces] for r in _build_rows(pieces, split)]


# ---- T2 rows and T3 candidates ---------------------------------------------------------------


def test_constants_are_the_frozen_ones() -> None:
    assert (ROW_CENTRE_TOL, MAX_ROW_GAP, MAX_BRIDGE_ROWS, EDGE_TOLERANCE) == (0.3, 3.0, 2, 2.0)
    assert (ABSORB_OVERLAP, MARGIN_BAND, MAX_HEADER_ROWS, MIN_FULL_ROWS) == (0.4, 0.12, 3, 3)


def test_cells_two_points_apart_form_one_row_and_four_points_do_not() -> None:
    near = [frag("Alpha", 40, 100), frag("1,5", 150, 102), frag("2,5", 260, 98)]
    assert rows_of(near) == [["Alpha", "1,5", "2,5"]]
    far = [frag("Alpha", 40, 100), frag("1,5", 150, 104)]
    assert rows_of(far) == [["Alpha"], ["1,5"]]


def test_two_points_apart_rows_make_a_table() -> None:
    lines = [
        ln
        for i, cells in enumerate(DATA)
        for ln in (
            frag(cells[0], 40, 200 + 14 * i, x1=90, group=i),
            *(
                frag(t, x, 202 + 14 * i, x1=x + 50, group=i)
                for t, x in zip(cells[1:], XS[1:], strict=True)
            ),
        )
    ]
    assert [t["rows"] for t in tables(lines)] == [4]


def test_fragments_overlapping_in_x_never_share_a_row() -> None:
    lines = [frag("Alpha", 40, 100, x1=100), frag("Beta", 90, 100, x1=150)]
    assert rows_of(lines) == [["Alpha"], ["Beta"]]
    touching = [frag("Alpha", 40, 100, x1=100), frag("Beta", 100.5, 100, x1=150)]
    assert rows_of(touching) == [["Alpha", "Beta"]]  # an overlap of 1 pt or less is tolerated


def test_the_nearest_row_wins_and_input_order_does_not_matter() -> None:
    a, b, c = frag("a", 40, 100), frag("b", 150, 100), frag("c", 260, 106)
    assert rows_of([c, b, a]) == rows_of([a, b, c])


def test_two_column_page_keeps_other_groups_apart_and_joins_the_same_group() -> None:
    left, right = frag("Label", 40, 100, x1=100, group=1), frag("1,5", 360, 100, group=2)
    assert rows_of([left, right], split=300.0) == [["Label"], ["1,5"]]
    assert rows_of([left, right], split=None) == [["Label", "1,5"]]
    same = frag("1,5", 360, 100, group=1)
    assert rows_of([left, same], split=300.0) == [["Label", "1,5"]]


def test_a_fragment_beside_the_centre_is_not_cut_off() -> None:
    wide = frag("Wide", 250, 100, x1=350, group=1)  # spans the centre: wholly on neither side
    assert rows_of([frag("a", 40, 100, group=2), wide], split=300.0) == [["a", "Wide"]]


def test_all_mono_row_and_dot_leader_row_are_no_candidates() -> None:
    assert tables(grid(DATA)) != []
    assert tables(grid(DATA, mono=True)) == []
    mixed = [*row(DATA[0], 200, group=0, mono=True), frag("x", 400, 200)]
    assert tables(mixed + grid(DATA[1:], y0=214)) != []
    leaders = [
        [t.replace("Alpha", "Alpha ........").replace("Beta", "Beta ......") for t in cells]
        for cells in DATA
    ]
    assert tables(grid(leaders)) == []


# ---- T4 runs and T6 columns ------------------------------------------------------------------


def test_rows_in_separate_groups_and_shuffled_order_give_one_table() -> None:
    lines = grid(DATA)
    shuffled = [lines[i] for i in (13, 4, 9, 0, 15, 2, 7, 11, 1, 14, 5, 8, 3, 12, 6, 10)]
    assert len(shuffled) == len(lines)
    (table,) = tables(shuffled)
    assert [c["text"] for c in table["cells"] if c["col"] == 0] == [r[0] for r in DATA]
    assert table_lines(shuffled) == ["\t".join(r) for r in DATA]


def _two_blocks(gap: float) -> list[RawLine]:
    first = grid(DATA[:3], y0=200)  # last row bottom: 238
    return first + grid(DATA[:3], y0=238 + gap)


def test_a_gap_of_2_9_heights_continues_the_run_and_3_1_ends_it() -> None:
    assert [t["rows"] for t in tables(_two_blocks(29.0))] == [6]
    assert [t["rows"] for t in tables(_two_blocks(31.0))] == [3, 3]


def test_a_third_consecutive_one_cell_row_ends_the_table() -> None:
    def build(groups: int) -> list[RawLine]:
        lines = grid(DATA[:3], y0=200)
        for i in range(groups):
            lines.append(frag("Group", 40, 242 + 14 * i, x1=90, group=10 + i))
        return lines + grid(DATA[:3], y0=242 + 14 * groups)

    assert [t["rows"] for t in tables(build(2))] == [8]
    assert [t["rows"] for t in tables(build(3))] == [3, 3]


def test_a_line_wider_than_the_table_between_two_groups_gives_two_tables() -> None:
    wide = frag("A caption that is wider than the table below it", 20, 242, x1=480, group=20)
    lines = [*grid(DATA[:3], y0=200), wide, *grid(DATA[:3], y0=256)]
    assert [t["rows"] for t in tables(lines)] == [3, 3]
    narrow = frag("A group label", 40, 242, x1=120, group=20)
    assert [t["rows"] for t in tables([*grid(DATA[:3]), narrow, *grid(DATA[:3], y0=256)])] == [7]


def test_a_header_fragment_over_two_columns_gets_span_two() -> None:
    xs = (40.0, 130.0, 220.0, 310.0, 400.0)
    head1 = [
        frag("Development set", 130, 100, x1=270, group=0),
        frag("Held-out test set", 310, 100, x1=450, group=0),
    ]
    head2 = row(("Model", "R1", "R2", "R1", "R2"), 114, xs=xs, group=1)
    body = [
        ln
        for i in range(3)
        for ln in row(("Name", "1,5", "2,5", "3,5", "4,5"), 128 + 14 * i, xs=xs, group=2 + i)
    ]
    (table,) = tables(head1 + head2 + body)
    assert (table["rows"], table["cols"], table["header_rows"]) == (5, 5, 2)
    assert table["columns"] == [
        "Model",
        "Development set R1",
        "Development set R2",
        "Held-out test set R1",
        "Held-out test set R2",
    ]
    spans = {(c["row"], c["col"]): c["span"] for c in table["cells"] if c["row"] == 0}
    assert spans == {(0, 1): 2, (0, 3): 2}


def test_a_column_seen_in_one_fragment_only_is_not_a_column() -> None:
    stray = frag("stray", 480, 242, x1=520, group=3)  # in the fourth row, in no column
    (table,) = tables([*grid(DATA), stray])
    assert (table["rows"], table["cols"]) == (3, 4)  # the run is cut at the fourth row
    assert all(c["text"] != "stray" for c in table["cells"])
    # a stray fragment in the middle cuts the run into two parts that are both too short
    assert tables([*grid(DATA), frag("stray", 480, 228, x1=520, group=2)]) == []


# ---- T8 absorb, T9 trim, T10 header ----------------------------------------------------------


def _label_row_lines(extra: Sequence[RawLine] = ()) -> list[RawLine]:
    above = grid(DATA[:2], y0=160)
    wrapped = [
        frag("Long label -", 40, 200, x1=110, group=5),
        *(frag(t, x, 205.5, x1=x + 50, group=6) for t, x in zip(DATA[2][1:], XS[1:], strict=True)),
        frag("(second line)", 40, 211, x1=110, group=7),
    ]
    return above + wrapped + grid(DATA[3:], y0=230) + list(extra)


def test_two_line_label_with_centred_numbers_is_one_cell_of_one_row() -> None:
    (table,) = tables(_label_row_lines())
    assert (table["rows"], table["cols"]) == (4, 4)
    cells = {(c["row"], c["col"]): c["text"] for c in table["cells"]}
    assert cells[(2, 0)] == "Long label - (second line)"
    assert [cells[(2, c)] for c in (1, 2, 3)] == list(DATA[2][1:])
    assert "\n" not in cells[(2, 0)] and "\t" not in cells[(2, 0)]


def test_a_label_row_over_an_occupied_column_is_not_merged() -> None:
    clash = frag("clash", 150, 210, x1=190, group=8)  # column 2 of the wrapped row is taken
    assert [t["rows"] for t in tables(_label_row_lines([clash]))] == [5]


def test_a_next_row_without_overlap_is_not_merged() -> None:
    (table,) = tables(
        [*grid(DATA[:3]), frag("Group", 40, 242, x1=90, group=9), *grid(DATA[3:], y0=256)]
    )
    assert table["rows"] == 5
    assert [c["text"] for c in table["cells"] if c["col"] == 0] == [
        "Alpha",
        "Beta",
        "Gamma",
        "Group",
        "Delta",
    ]


def test_leading_and_trailing_one_cell_rows_are_dropped() -> None:
    top = [frag("Table", 40, 186, x1=70, group=30), frag("3", 75, 186, x1=95, group=30)]
    bottom = [frag("End", 40, 270, x1=70, group=31), frag("note", 75, 270, x1=95, group=31)]
    lines = top + grid(DATA, y0=200) + bottom
    assert len(tables(lines)) == 1
    assert table_lines(lines) == ["\t".join(r) for r in DATA]


@pytest.mark.parametrize(("gap", "rows"), [(15.0, 4), (5.0, 5)])
def test_margin_band_drops_a_running_head_only_at_a_large_gap(gap: float, rows: int) -> None:
    head = [frag("12", 40, 20, x1=60, group=40), frag("Chapter", 260, 20, x1=320, group=40)]
    (table,) = tables(head + grid(DATA, y0=30 + gap))  # the head's bottom is at 30
    assert table["rows"] == rows


@pytest.mark.parametrize(("gap", "rows"), [(18.0, 4), (5.0, 5)])
def test_a_running_foot_in_the_bottom_band_is_dropped_the_same_way(gap: float, rows: int) -> None:
    foot = [frag("12", 40, 770, x1=60, group=40), frag("Chapter", 260, 770, x1=320, group=40)]
    last_top = 770 - gap - 10  # the last table row ends `gap` above the foot
    (table,) = tables(grid(DATA, y0=last_top - 3 * 14) + foot)
    assert table["rows"] == rows


@pytest.mark.parametrize("header", [0, 1, 2, 3])
def test_header_rows_are_the_leading_rows_without_a_number(header: int) -> None:
    names = [
        ("Name", "Col A", "Col B", "Col C"),
        ("Item", "Unit", "Unit", "Unit"),
        ("x", "y", "z", "w"),
    ]
    rows = [*names[:header], *DATA]
    (table,) = tables(grid(rows))
    assert table["header_rows"] == header
    assert table["rows"] == len(rows)


def test_at_most_three_rows_are_header_rows() -> None:
    names = [("Name", "A", "B", "C")] * 4
    (table,) = tables(grid([*names, *DATA]))
    assert table["header_rows"] == MAX_HEADER_ROWS
    assert table["columns"] == ["Name Name Name", "A A A", "B B B", "C C C"]


def test_a_one_cell_title_above_the_header_row_is_left_out() -> None:
    title = frag("Results of the experiments on all data sets", 40, 170, x1=420, group=50)
    lines = [title, *grid([("Model", "F1", "Acc", "Time"), *DATA], y0=186)]
    (table,) = tables(lines)
    assert table["header_rows"] == 1
    assert all("Results" not in c["text"] for c in table["cells"])
    assert table["columns"] == ["Model", "F1", "Acc", "Time"]


# ---- T12 emit and the statement fixture ------------------------------------------------------


def test_marker_group_text_font_and_boxes() -> None:
    lines = grid(DATA)
    long_bold = frag("Alpha-long-name", 40, 200, x1=140, font="Helvetica-Bold", bold=True)
    lines[0] = long_bold
    before = frag("Intro paragraph line", 40, 150, x1=200, group=60)
    after = frag("Outro", 40, 400, x1=80, group=61)
    out, found = find_tables([before, *lines, after], PAGE_W, PAGE_H)
    assert list(found) == [-1]
    assert out[0] is before and out[2] is after and len(out) == 3
    marker = out[1]
    assert (marker.group, marker.mono, marker.rebuilt) == (-1, False, False)
    assert marker.text.count("\n") == found[-1]["rows"] - 1
    assert all(r.count("\t") == found[-1]["cols"] - 1 for r in marker.text.split("\n"))
    assert marker.bbox == (40.0, 200.0, 420.0, 252.0)
    assert (marker.font, marker.size, marker.bold) == ("Helvetica-Bold", 10.0, True)


def test_marker_sits_at_the_first_fragment_in_text_layer_order() -> None:
    lines = grid(DATA)
    scrambled = [lines[9], *lines[:9], *lines[10:]]
    other = frag("Other", 40, 600, x1=80, group=70)
    out, _ = find_tables([other, *scrambled], PAGE_W, PAGE_H)
    assert out[0] is other
    assert out[1].group == -1 and len(out) == 2


def test_two_tables_are_numbered_in_order_of_their_marker() -> None:
    lower = grid(DATA, y0=500)
    upper = grid(DATA[:3], y0=200)
    out, found = find_tables([*lower, *upper], PAGE_W, PAGE_H)
    assert [ln.group for ln in out] == [-1, -2]
    assert [t["rows"] for t in found.values()] == [4, 3]  # the first marker is the lower table


def test_boxes_are_rounded_to_one_decimal_and_cells_never_hold_tabs() -> None:
    lines = [
        frag("Al\tpha", 40.123, 200.04, x1=90.07, group=0),
        frag("1,5", 150, 200, x1=200, group=0),
        *grid(DATA[1:], y0=214),
    ]
    (table,) = tables(lines)
    first = table["cells"][0]
    assert first["text"] == "Al pha"
    assert first["bbox"][0] == 40.1 and first["bbox"][2] == 90.1
    assert all(round(v, 1) == v for c in table["cells"] for v in c["bbox"])
    assert all(round(v, 1) == v for xs in table["col_x"] for v in xs)


def test_the_result_is_deterministic_and_the_input_is_untouched() -> None:
    lines = tuple(grid(DATA))
    first = find_tables(lines, PAGE_W, PAGE_H)
    assert find_tables(lines, PAGE_W, PAGE_H) == first
    assert lines == tuple(grid(DATA))


def test_blank_lines_and_empty_pages_pass_through() -> None:
    blank = frag("   ", 40, 150, x1=60, group=80)
    out, found = find_tables([blank, *grid(DATA)], PAGE_W, PAGE_H)
    assert out[0] is blank and len(out) == 2 and len(found) == 1
    assert find_tables([], PAGE_W, PAGE_H) == ([], {})
    assert find_tables([blank], 0.0, 0.0) == ([blank], {})


def _statement(tmp_path: Path, page: int) -> tuple[list[RawLine], list[RawLine], dict[int, Table]]:
    width, height = STATEMENT_SIZE
    pdf = make_pdf(tmp_path / "s.pdf", statement_pages(), width=width, height=height)
    raw = read_pdf(pdf).pages[page - 1]
    out, found = find_tables(raw.lines, raw.width, raw.height)
    return raw.lines, out, found


def test_statement_page_one_is_one_nine_by_five_table(tmp_path: Path) -> None:
    lines, _, found = _statement(tmp_path, 1)
    assert len(lines) == 40  # the reader's fragments: every cell is its own line
    (table,) = found.values()
    assert (table["rows"], table["cols"], table["header_rows"]) == (9, 5, 2)
    assert table["columns"] == [
        "Efek Security",
        "Jumlah Unit Units",
        "Nilai Beli Cost",
        "Nilai Pasar Market Value",
        "Laba/Rugi Gain/Loss",
    ]
    cells = {(c["row"], c["col"]): c for c in table["cells"]}
    assert cells[(2, 0)]["text"] == "Reksa Dana" and (2, 1) not in cells
    assert cells[(5, 0)]["text"] == "Saham dan Deposito" and (5, 2) not in cells
    assert cells[(6, 0)]["text"] == "Saham Contoh Tbk - (kelas reguler)"
    assert cells[(6, 4)]["text"] == "-225.000,00"
    assert cells[(8, 0)]["text"] == "Total" and (8, 1) not in cells and (8, 2) in cells
    assert [r for r, _ in cells if _ == 0] == list(range(9))


def test_statement_page_two_is_one_six_by_five_table(tmp_path: Path) -> None:
    _, out, found = _statement(tmp_path, 2)
    (table,) = found.values()
    assert (table["rows"], table["cols"], table["header_rows"]) == (6, 5, 1)
    assert table["columns"] == ["Tanggal", "Keterangan", "Debit", "Kredit", "Saldo"]
    cells = {(c["row"], c["col"]): c["text"] for c in table["cells"]}
    assert cells[(3, 4)] == "2.604.166,67"
    texts = [ln.text.strip() for ln in out if ln.group >= 0]
    assert texts[0] == "Mutasi Rekening" and texts[1].startswith("Catatan")
    assert len(texts) == 4  # title and the three paragraph lines, nothing else
    assert sum(1 for ln in out if ln.group < 0) == 1 and len(out) == 5


def test_statement_lines_outside_the_table_are_the_same_objects_in_order(tmp_path: Path) -> None:
    lines, out, found = _statement(tmp_path, 1)
    kept = [ln for ln in out if ln.group >= 0]
    assert all(any(ln is src for src in lines) for ln in kept)
    assert kept == [ln for ln in lines if any(ln is k for k in kept)]
    texts = [ln.text.strip() for ln in kept]
    assert texts == ["Laporan Portofolio", "Nasabah: Budi Contoh", "Periode: 01-10 Desember 2026"]
    first_missing = next(i for i, ln in enumerate(lines) if not any(ln is k for k in kept))
    assert out[first_missing].group == -1 and len(found) == 1


def test_statement_cell_boxes_are_within_two_points_of_the_reader_fragments(tmp_path: Path) -> None:
    for page in (1, 2):
        lines, _, found = _statement(tmp_path, page)
        (table,) = found.values()
        for cell in table["cells"]:
            texts = cell["text"].split(" - ") if " - (" in cell["text"] else [cell["text"]]
            boxes = [ln.bbox for ln in lines if ln.text.strip() in (texts[0], f"{texts[0]} -")]
            if len(texts) == 2:  # the label printed on two lines: the cell box is their union
                second = [ln.bbox for ln in lines if ln.text.strip() == texts[1]]
                boxes = [(a[0], a[1], max(a[2], b[2]), b[3]) for a in boxes for b in second]
            assert any(
                all(abs(p - q) <= 2 for p, q in zip(box, cell["bbox"], strict=True))
                for box in boxes
            ), cell
