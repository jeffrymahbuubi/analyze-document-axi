"""Row joining of `pdf/rows.py` on hand-built `RawLine`s (no PDF)."""

import pytest

from analyze_document_axi.pdf.reader import RawLine, same_row
from analyze_document_axi.pdf.rows import (
    COLUMN_GAP,
    MAX_BACKSTEP,
    MIN_COLUMN_LINES,
    WIDE_GAP_EM,
    column_split,
    join_rows,
)

PAGE = 600.0
H = 12.0


def ln(
    text: str,
    x0: float,
    x1: float,
    *,
    y0: float = 100.0,
    height: float = H,
    group: int = 0,
    size: float = 10.0,
    font: str = "Helvetica",
    bold: bool = False,
    mono: bool = False,
) -> RawLine:
    return RawLine(text, (x0, y0, x1, y0 + height), font, size, bold, mono, group)


def code(text: str, x0: float, *, y0: float = 100.0, group: int = 0, cw: float = 6.0) -> RawLine:
    return ln(text, x0, x0 + cw * len(text), y0=y0, group=group, font="Courier", mono=True)


# ---- same_row ---------------------------------------------------------------------------------


def test_same_row_table() -> None:
    base = ln("a", 0, 10)
    assert same_row(base, ln("b", 20, 30))
    assert not same_row(base, ln("b", 20, 30, group=1))  # other MuPDF block
    assert same_row(base, ln("b", 20, 30, y0=106.0))  # overlap is exactly half
    assert not same_row(base, ln("b", 20, 30, y0=106.5))  # less than half
    assert not same_row(base, ln("b", 20, 30, y0=130.0))  # no overlap
    assert not same_row(base, ln("b", 20, 30, height=0.0))  # zero-height box


# ---- column_split -----------------------------------------------------------------------------


def wide_lines(n_left: int, n_right: int, *, width: float = 200.0) -> list[RawLine]:
    out = [ln(f"l{i}", 50, 50 + width, y0=100.0 + 20 * i, group=i) for i in range(n_left)]
    out += [ln(f"r{i}", 320, 320 + width, y0=100.0 + 20 * i, group=10 + i) for i in range(n_right)]
    return out


def test_column_split_three_and_three() -> None:
    assert MIN_COLUMN_LINES == 3
    assert column_split(wide_lines(3, 3), PAGE) == 300.0


def test_column_split_two_and_three_is_none() -> None:
    assert column_split(wide_lines(2, 3), PAGE) is None
    assert column_split(wide_lines(3, 2), PAGE) is None


def test_column_split_ignores_narrow_cells() -> None:
    narrow = wide_lines(5, 5, width=100.0)  # a quarter of 600 is 150
    assert column_split(narrow, PAGE) is None
    # narrow cells on top of two wide lines per side still count nothing
    assert column_split(wide_lines(2, 2) + narrow, PAGE) is None
    assert column_split(wide_lines(3, 3) + narrow, PAGE) == 300.0


def test_column_split_line_across_centre_counts_for_neither_side() -> None:
    lines = [*wide_lines(2, 3), ln("across", 100, 500, y0=400.0)]
    assert column_split(lines, PAGE) is None


def test_column_split_no_width() -> None:
    assert column_split(wide_lines(3, 3), 0.0) is None


# ---- row building -----------------------------------------------------------------------------


def test_label_and_title_are_one_line() -> None:
    label = ln("1.2", 50, 70, bold=True)
    title = ln("Overview", 80, 130, bold=True)
    [row] = join_rows([label, title], PAGE)
    assert row.text == "1.2 Overview"
    assert row.bbox == (50, 100, 130, 112)
    assert row.group == 0


def test_three_fragments() -> None:
    lines = [ln("a", 50, 60), ln("b", 65, 75), ln("c", 80, 90)]
    [row] = join_rows(lines, PAGE)
    assert row.text == "a b c"
    assert row.bbox[0] == 50 and row.bbox[2] == 90


def test_step_back_half_point_joins_two_points_does_not() -> None:
    assert MAX_BACKSTEP == 1.0
    [row] = join_rows([ln("a", 50, 100), ln("b", 99.5, 130)], PAGE)
    assert row.text == "a b"
    rows = join_rows([ln("a", 50, 100), ln("b", 98, 130)], PAGE)
    assert [r.text for r in rows] == ["a", "b"]


def test_other_group_is_not_joined() -> None:
    rows = join_rows([ln("a", 50, 60), ln("b", 70, 80, group=1)], PAGE)
    assert [r.text for r in rows] == ["a", "b"]


def test_different_rows_are_not_joined() -> None:
    rows = join_rows([ln("a", 50, 60), ln("b", 70, 80, y0=114.0)], PAGE)
    assert [r.text for r in rows] == ["a", "b"]


def test_whitespace_only_line_is_dropped_and_does_not_break_a_row() -> None:
    blank = ln("   ", 62, 66)
    rows = join_rows([ln("a", 50, 60), blank, ln("b", 70, 80)], PAGE)
    assert [r.text for r in rows] == ["a b"]
    only = join_rows([blank, ln(" \t ", 90, 95, y0=300.0)], PAGE)
    assert only == []


def test_single_fragment_is_the_same_object() -> None:
    a = ln("alone", 50, 90)
    b = ln("next line", 50, 120, y0=130.0)
    out = join_rows([a, b], PAGE)
    assert out[0] is a and out[1] is b


def test_order_is_never_changed() -> None:
    lines = [ln("z", 300, 310, y0=100.0), ln("y", 50, 60, y0=130.0), ln("x", 70, 80, y0=130.0)]
    assert [r.text for r in join_rows(lines, PAGE)] == ["z", "y x"]


def test_guard_refuses_across_centre_but_joins_inside_a_column() -> None:
    page = wide_lines(3, 3)
    # one row drawn across the gutter: left cell, left cell, right cell
    row = [
        ln("a", 50, 100, y0=300.0, group=20),
        ln("b", 110, 160, y0=300.0, group=20),
        ln("c", 330, 380, y0=300.0, group=20),
    ]
    out = join_rows(page + row, PAGE)
    assert [r.text for r in out[6:]] == ["a b", "c"]
    # the same row on a page without two columns joins everything
    [whole] = join_rows(row, PAGE)
    assert whole.text.startswith("a b") and whole.text.endswith("c")


# ---- text rows --------------------------------------------------------------------------------


def test_wide_gap_is_a_tab_and_narrow_gap_a_space() -> None:
    assert WIDE_GAP_EM == 3.0 and COLUMN_GAP == "\t"
    [narrow] = join_rows([ln("a", 0, 10), ln("b", 39.0, 49)], PAGE)  # gap 29 = 2.9 sizes
    assert narrow.text == "a b"
    [wide] = join_rows([ln("a", 0, 10), ln("b", 40.0, 50)], PAGE)  # gap 30 = 3.0 sizes
    assert wide.text == "a\tb"


def test_larger_font_size_decides_the_gap_threshold() -> None:
    small = ln("a", 0, 10, size=10.0)
    big = ln("b", 40, 60, size=20.0)  # gap 30 < 3 * 20
    [row] = join_rows([small, big], PAGE)
    assert row.text == "a b"
    far = ln("b", 70, 90, size=20.0)  # gap 60 = 3 * 20
    [row] = join_rows([small, far], PAGE)
    assert row.text == "a\tb"


def test_fragment_with_edge_space_gives_no_double_space() -> None:
    [row] = join_rows([ln("a ", 0, 12), ln(" b", 16, 28)], PAGE)
    assert row.text == "a b"
    [row] = join_rows([ln("a  ", 0, 12), ln("  b", 100, 112)], PAGE)
    assert row.text == "a\tb"


def test_mixed_mono_and_text_row_is_not_mono() -> None:
    text = ln("Call", 50, 80)
    mono = code("foo()", 85)
    [row] = join_rows([text, mono, ln("now", 125, 145)], PAGE)
    assert row.text == "Call foo() now"
    assert not row.mono
    assert not row.rebuilt


def test_font_of_the_fragment_with_most_ink() -> None:
    label = ln("1.", 50, 62, bold=True, font="Bold", size=12.0)
    body = ln("A longer body", 70, 150, bold=False, font="Regular", size=10.0)
    [row] = join_rows([label, body], PAGE)
    assert (row.font, row.size, row.bold) == ("Regular", 10.0, False)
    [row] = join_rows(
        [ln("abc", 50, 70, font="First", size=9.0), ln("xyz", 75, 95, font="Second")], PAGE
    )
    assert (row.font, row.size) == ("First", 9.0)  # first one on a tie


def test_box_is_the_union() -> None:
    a = ln("a", 50, 60, y0=100.0, height=12.0)
    b = ln("b", 70, 90, y0=98.0, height=16.0)
    [row] = join_rows([a, b], PAGE)
    assert row.bbox == (50, 98, 90, 114)


# ---- code rows --------------------------------------------------------------------------------


def test_code_gap_of_seven_characters_gives_seven_spaces() -> None:
    left = code("x = 1", 50)  # ends at 80
    right = code("# note", 80 + 7 * 6.0)
    [row] = join_rows([left, right], PAGE)
    assert row.text == "x = 1" + " " * 7 + "# note"
    assert row.mono and row.rebuilt


def test_code_gap_below_half_a_character_gives_one_space() -> None:
    left = code("ab", 50)  # ends at 62
    right = code("cd", 62 + 1.0)
    [row] = join_rows([left, right], PAGE)
    assert row.text == "ab cd"
    [touching] = join_rows([left, code("cd", 62.0)], PAGE)
    assert touching.text == "ab cd"


def test_code_fragment_text_is_not_stripped() -> None:
    left = code("a  ", 50)  # ends at 68
    right = code("  b", 68 + 12.0)
    [row] = join_rows([left, right], PAGE)
    assert row.text == "a  " + "  " + "  b"


def test_rebuilt_only_on_joined_mono_rows() -> None:
    single = code("single", 50)
    assert join_rows([single], PAGE)[0].rebuilt is False
    [text_row] = join_rows([ln("a", 50, 60), ln("b", 70, 80)], PAGE)
    assert text_row.rebuilt is False
    [code_row] = join_rows([code("a", 50), code("b", 70)], PAGE)
    assert code_row.rebuilt is True


def test_code_row_font_comes_from_the_longest_fragment() -> None:
    [row] = join_rows([code("ab", 50), code("long_name", 80)], PAGE)
    assert row.font == "Courier" and row.mono


# ---- determinism ------------------------------------------------------------------------------


def test_same_input_twice_gives_equal_output() -> None:
    lines = [
        *wide_lines(3, 3),
        ln("1.2", 50, 70, y0=300.0, group=30),
        ln("Title", 120, 160, y0=300.0, group=30),
        code("a", 50, y0=330.0, group=31),
        code("b", 90, y0=330.0, group=31),
    ]
    assert join_rows(lines, PAGE) == join_rows(list(lines), PAGE)


@pytest.mark.parametrize("n", [0, 1])
def test_empty_and_tiny_input(n: int) -> None:
    lines = [ln("only", 50, 90)][:n]
    assert join_rows(lines, PAGE) == lines
