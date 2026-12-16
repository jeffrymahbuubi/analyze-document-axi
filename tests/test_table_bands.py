"""Rule N of add-word-table-rules: lines, words and "not a wrap" (`pdf/table_bands.py`).

Every function is tested on hand-built `Piece`s, each threshold from both sides. The numbers are
chosen so that every sum is exact in binary floating point. Invented data only.
"""

import itertools

import pytest

from analyze_document_axi.pdf.raw import RawLine
from analyze_document_axi.pdf.table_bands import (
    FREE_MARGIN,
    LINE_STEP,
    RUNNING_WORDS,
    SPACE,
    Line,
    any_free,
    free_break,
    line_text,
    lines_of,
    numeric_lines,
    running_text,
    same_rows,
    width,
)
from analyze_document_axi.pdf.table_rows import Piece

_index = itertools.count()


def frag(
    text: str, x0: float, x1: float, centre: float, size: float = 10.0, height: float = 10.0
) -> Piece:
    """A fragment between `x0` and `x1` whose vertical centre is `centre`."""
    box = (x0, centre - height / 2, x1, centre + height / 2)
    return Piece(next(_index), RawLine(text, box, "Helvetica", size, False, False, 0))


def line(text: str, x0: float, x1: float, centre: float = 100.0, size: float = 10.0) -> Line:
    return [frag(text, x0, x1, centre, size)]


def text_lines(texts: list[str], x0: float, x1: float, top: float = 100.0) -> list[Line]:
    """One fragment per line, 12 points apart, all `x1 - x0` wide."""
    return [line(t, x0, x1, top + 12 * i) for i, t in enumerate(texts)]


def test_constants_are_frozen() -> None:
    assert (LINE_STEP, SPACE, FREE_MARGIN, RUNNING_WORDS) == (0.5, 0.25, 0.5, 4)


# ---- lines_of --------------------------------------------------------------------------------


def test_lines_of_empty_and_one_fragment() -> None:
    assert lines_of([]) == []
    only = frag("Alpha", 10, 50, 100)
    assert lines_of([only]) == [[only]]


def test_lines_of_separates_lines_in_order() -> None:
    a, b, c = frag("a", 10, 20, 100), frag("b", 10, 20, 112), frag("c", 10, 20, 124)
    assert lines_of([c, a, b]) == [[a], [b], [c]]


def test_lines_of_fragments_of_one_line_out_of_order() -> None:
    left, middle, right = frag("a", 10, 20, 100), frag("b", 30, 40, 101), frag("c", 50, 60, 100)
    low, high = frag("x", 10, 20, 112), frag("y", 30, 40, 112)
    result = lines_of([high, right, low, middle, left])
    assert [{p.line.text for p in ln} for ln in result] == [{"a", "b", "c"}, {"x", "y"}]
    assert result[0] == [left, right, middle]  # by centre, then x0


def test_lines_of_threshold_from_both_sides() -> None:
    upper = frag("a", 10, 20, 100)
    on = frag("b", 30, 40, 105)  # exactly LINE_STEP * 10 below: still the same line
    off = frag("c", 30, 40, 105.5)  # just beyond
    assert len(lines_of([upper, on])) == 1
    assert len(lines_of([upper, off])) == 2


def test_lines_of_uses_the_smaller_height() -> None:
    small = frag("a", 10, 20, 100, height=10.0)
    big = frag("b", 30, 40, 105, height=30.0)  # 5 <= 0.5 * min(10, 30)
    far = frag("c", 30, 40, 105.5, height=30.0)  # 5.5 > 0.5 * 10, though < 0.5 * 30
    assert len(lines_of([small, big])) == 1
    assert len(lines_of([small, far])) == 2


def test_lines_of_compares_with_the_fragment_before() -> None:
    a, b, c = frag("a", 10, 20, 100), frag("b", 30, 40, 104), frag("c", 50, 60, 108)
    assert len(lines_of([a, b, c])) == 1  # 4 and 4 each within 5, though c is 8 below a


# ---- width, line_text ------------------------------------------------------------------------


def test_width_of_empty_one_and_several() -> None:
    assert width([]) == 0.0
    assert width(line("Alpha", 10, 55)) == 45.0
    assert width([frag("b", 70, 90, 100), frag("a", 10, 30, 100)]) == 80.0


def test_line_text_orders_strips_and_joins_with_one_space() -> None:
    parts = [
        frag(" world ", 60, 90, 100),
        frag("Hello", 10, 40, 100),
        frag("again\t", 95, 120, 100),
    ]
    assert line_text(parts) == "Hello world again"
    assert line_text([]) == ""
    assert line_text(line(" x ", 0, 5)) == "x"


# ---- free_break ------------------------------------------------------------------------------


def test_free_break_threshold_from_both_sides() -> None:
    upper = line("Alpha beta", 0, 50)
    lower = line("Beta test", 0, 90)  # "Beta" = 4 of 9 characters of 90 points = 40
    # 50 + SPACE * 10 + 40 = 92.5 must stay FREE_MARGIN * 10 = 5 inside the room
    assert free_break(upper, lower, 97.5)
    assert free_break(upper, lower, 120.0)
    assert not free_break(upper, lower, 97.4)
    assert not free_break(upper, lower, 60.0)


def test_free_break_first_word_without_a_space_after_it() -> None:
    upper = line("Short", 0, 20)
    lower = line("Supercalifragilistic", 0, 100)  # the whole line is the first word
    assert free_break(upper, lower, 127.5)  # 20 + 2.5 + 100 + 5
    assert not free_break(upper, lower, 127.4)


def test_free_break_word_taken_from_a_line_of_several_fragments() -> None:
    upper = line("Alpha", 0, 50)
    lower = [frag("Beta", 0, 40, 112), frag("test", 50, 90, 112)]  # "Beta test": 40 of 90
    assert free_break(upper, lower, 97.5)
    assert not free_break(upper, lower, 97.4)


def test_free_break_uses_the_size_of_the_first_fragment_of_upper() -> None:
    upper = line("Alpha", 0, 50, size=20.0)
    lower = line("Beta test", 0, 90)
    # 50 + 0.25 * 20 + 40 = 95 inside inner - 0.5 * 20
    assert free_break(upper, lower, 105.0)
    assert not free_break(upper, lower, 104.9)
    mixed = [frag("Alpha", 0, 25, 100, size=10.0), frag("beta", 25, 50, 100, size=20.0)]
    assert free_break(mixed, lower, 97.5)  # only the first fragment's size counts


def test_free_break_empty_lines_are_not_free() -> None:
    assert not free_break([], line("Beta", 0, 40), 500.0)
    assert not free_break(line("Alpha", 0, 50), [], 500.0)
    assert not free_break(line("Alpha", 0, 50), line("  ", 0, 40), 500.0)


def test_scenario_short_entries() -> None:
    # A column 111 points between its walls (103 usable): `constant` above a longer entry.
    upper = line("constant", 0, 40)
    lower = line("logarithmic (for any b)", 0, 92)  # "logarithmic" = 11 of 23 characters = 44
    assert free_break(upper, lower, 103.0)  # 40 + 2.5 + 44 = 86.5 <= 98


def test_scenario_wrapped_sentence() -> None:
    # A cell that may use 144 points: `Can generate content` needs 142 with the next word.
    upper = line("Can generate content", 0, 129.5)
    lower = line("on a wide array of", 0, 90)  # "on" = 2 of 18 characters = 10
    assert 129.5 + 2.5 + 10 == 142.0
    assert not free_break(upper, lower, 144.0)  # fits, but not with half a text height to spare
    assert free_break(upper, lower, 147.0)


# ---- numeric_lines ---------------------------------------------------------------------------


def test_numeric_lines_numbers_and_placeholders() -> None:
    assert numeric_lines(text_lines(["12", "3.4%"], 0, 20))
    assert numeric_lines(text_lines(["49/31", "-"], 0, 20))  # a placeholder beside a number
    assert numeric_lines(text_lines(["n/a", "7", "\u2013"], 0, 20))


def test_numeric_lines_needs_two_lines_and_one_number() -> None:
    assert not numeric_lines([])
    assert not numeric_lines(text_lines(["12"], 0, 20))
    assert not numeric_lines(text_lines(["-", "n/a"], 0, 20))  # placeholders only


def test_numeric_lines_one_word_breaks_it() -> None:
    assert not numeric_lines(text_lines(["12", "Total", "5"], 0, 20))
    assert not numeric_lines(text_lines(["12", "Total 5"], 0, 20))


# ---- same_rows -------------------------------------------------------------------------------


def two_cells(offset: float, second: list[str] | None = None) -> list[list[Line]]:
    """Two cells of three lines; the second sits `offset` points lower."""
    first_cell = text_lines(["Alpha", "Beta", "Gamma"], 0, 40, top=100.0)
    second_cell = text_lines(second or ["One", "Two", "Three"], 60, 100, top=100.0 + offset)
    return [first_cell, second_cell]


def test_same_rows_side_by_side() -> None:
    assert same_rows(two_cells(0.0), 3)
    assert same_rows(two_cells(0.0), 1)


def test_same_rows_minimum_lines_from_both_sides() -> None:
    cells = two_cells(0.0)
    assert same_rows(cells, 3)
    assert not same_rows(cells, 4)


def test_same_rows_needs_two_cells() -> None:
    assert not same_rows([], 1)
    assert not same_rows([text_lines(["Alpha", "Beta", "Gamma"], 0, 40)], 1)


def test_same_rows_unequal_line_counts() -> None:
    assert not same_rows(two_cells(0.0, ["One", "Two"]), 1)
    assert not same_rows([text_lines(["A", "B"], 0, 40), []], 0)


def test_same_rows_offset_threshold_from_both_sides() -> None:
    assert same_rows(two_cells(5.0), 3)  # exactly LINE_STEP * 10
    assert not same_rows(two_cells(5.5), 3)
    assert same_rows(two_cells(-5.0), 3)
    assert not same_rows(two_cells(-5.5), 3)


def test_same_rows_uses_the_smaller_height() -> None:
    big = [[frag("A", 0, 40, 100, height=20.0)], [frag("B", 0, 40, 112, height=20.0)]]
    small = [[frag("C", 60, 100, 104, height=8.0)], [frag("D", 60, 100, 116, height=8.0)]]
    assert same_rows([big[0:1], small[0:1]], 1)  # 4 <= 0.5 * min(20, 8)
    far = [[frag("C", 60, 100, 104.5, height=8.0)], [frag("D", 60, 100, 116, height=8.0)]]
    assert not same_rows([big[0:1], far[0:1]], 1)  # 4.5 > 4 although < 0.5 * 20
    assert same_rows([big, small], 2)


def test_same_rows_every_line_number_is_checked() -> None:
    first = text_lines(["Alpha", "Beta", "Gamma"], 0, 40)
    second = text_lines(["One", "Two", "Three"], 60, 100)
    second[2] = line("Three", 60, 100, centre=100.0 + 24 + 6)  # only the last line is off
    assert not same_rows([first, second], 3)


def test_same_rows_fragments_of_one_line_out_of_order() -> None:
    cell_a = lines_of([frag("b", 30, 40, 101), frag("a", 0, 20, 100)])
    cell_b = lines_of([frag("d", 90, 100, 103), frag("c", 60, 70, 100)])
    assert [len(c) for c in (cell_a, cell_b)] == [1, 1]
    assert same_rows([cell_a, cell_b], 1)


# ---- any_free --------------------------------------------------------------------------------


def test_any_free_finds_one_pair_in_one_cell() -> None:
    wrap = text_lines(["Can generate content", "on a wide array of"], 0, 130)
    entries = [line("constant", 0, 40, 100.0), line("logarithmic (for any b)", 0, 92, 112.0)]
    assert any_free([wrap, entries], [144.0, 103.0])
    assert not any_free([wrap], [144.0])


def test_any_free_uses_each_cells_own_room() -> None:
    upper, lower = line("Alpha", 0, 50, 100.0), line("Beta test", 0, 90, 112.0)
    assert any_free([[upper, lower]], [97.5])
    assert not any_free([[upper, lower]], [97.4])
    assert any_free([[upper, lower], [upper, lower]], [97.4, 97.5])
    assert not any_free([[upper, lower], [upper, lower]], [97.4, 60.0])


def test_any_free_single_lines_and_empty_cells() -> None:
    assert not any_free([], [])
    assert not any_free([[], []], [100.0, 100.0])
    assert not any_free([[line("Alpha", 0, 50)]], [500.0])


def test_any_free_needs_one_room_per_cell() -> None:
    with pytest.raises(ValueError):
        any_free([[line("Alpha", 0, 50)], []], [100.0])


# ---- running_text ----------------------------------------------------------------------------


def test_running_text_full_lines_of_words() -> None:
    lines = text_lines(["the quick brown fox jumps", "over the lazy dog today"], 0, 100)
    assert running_text(lines, 100.0)  # 100 + 2.5 + word never fits
    assert running_text(lines + text_lines(["and then it sleeps"], 0, 100, 148), 100.0)


def test_running_text_a_free_break_is_not_running_text() -> None:
    lines = text_lines(["the quick brown fox jumps", "over the lazy dog today"], 0, 100)
    assert running_text(lines, 100.0)
    assert not running_text(lines, 200.0)  # the second line's first word would have fit


def test_running_text_median_words_from_both_sides() -> None:
    assert RUNNING_WORDS == 4
    assert running_text(text_lines(["one two three four", "five six seven eight"], 0, 100), 100.0)
    assert running_text(text_lines(["one two three", "four five six seven five"], 0, 100), 100.0)
    # words per line 3 and 4: median 3.5
    assert not running_text(text_lines(["one two three", "four five six seven"], 0, 100), 100.0)
    assert not running_text(text_lines(["one two three", "four five six"], 0, 100), 100.0)


def test_running_text_needs_two_lines() -> None:
    assert not running_text([], 100.0)
    assert not running_text(text_lines(["one two three four five six"], 0, 100), 100.0)
