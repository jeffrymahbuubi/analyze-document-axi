"""Fixed pitch by measure on plain span dicts (fix-book-captions-listings-code, unit U1)."""

from typing import Any

import pytest

from analyze_document_axi.pdf.pitch import (
    MAX_SPREAD,
    MIN_SAMPLE_CHARS,
    MIN_SAMPLES,
    SHORT_SPAN,
    PitchTable,
)
from analyze_document_axi.pdf.raw import RawLine

SIZE = 10.0
PITCH = 0.6  # width per character per point of size


def _named(font: str, flags: int) -> bool:
    return flags == 1 or "Mono" in font


def _span(
    text: str, font: str = "Code", pitch: float = PITCH, flags: int = 0, size: float = SIZE
) -> dict[str, Any]:
    width = len(text) * pitch * size
    return {
        "text": text,
        "font": font,
        "flags": flags,
        "size": size,
        "bbox": (0.0, 0.0, width, 9.0),
    }


def _line(text: str, mono: bool = False) -> RawLine:
    return RawLine(text, (0, 0, 10, 10), "F", SIZE, False, mono, 0)


def _table(texts: list[str], font: str = "Code", pitch: float = PITCH) -> PitchTable:
    table = PitchTable(_named)
    for text in texts:
        table.add_line([_span(text, font, pitch)])
    return table


def _distinct(count: int, length: int = 8) -> list[str]:
    return [chr(ord("a") + i) * length for i in range(count)]


def test_constants_are_frozen() -> None:
    assert (MIN_SAMPLE_CHARS, MIN_SAMPLES, MAX_SPREAD, SHORT_SPAN) == (8, 5, 0.005, 2)


def test_five_keys_make_a_fixed_font_and_four_do_not() -> None:
    assert _table(_distinct(5)).fixed_fonts() == {"Code"}
    assert _table(_distinct(4)).fixed_fonts() == frozenset()


def test_span_of_eight_characters_samples_and_seven_do_not() -> None:
    assert _table(_distinct(5, 8)).fixed_fonts() == {"Code"}
    assert _table(_distinct(5, 7)).fixed_fonts() == frozenset()


def test_white_space_does_not_count_towards_the_eight() -> None:
    texts = [f"{c}{c}{c}   {c}{c}{c}" for c in "abcde"]  # six letters, three spaces
    assert _table(texts).fixed_fonts() == frozenset()


def test_whitespace_only_span_is_never_sampled() -> None:
    table = _table(_distinct(4))
    table.add_line([_span(" " * 12, pitch=0.5)])
    assert table.fixed_fonts() == frozenset()  # a fifth key would have been added


def test_spread_within_and_beyond_the_limit() -> None:
    def build(last: float) -> PitchTable:
        table = _table(_distinct(4))
        table.add_line([_span("eeeeeeee", pitch=last)])
        return table

    assert build(PITCH * (1 + 0.004)).fixed_fonts() == {"Code"}
    assert build(PITCH * (1 + 0.006)).fixed_fonts() == frozenset()


def test_a_font_that_broke_the_spread_stays_broken() -> None:
    table = _table(_distinct(4))
    table.add_line([_span("eeeeeeee", pitch=PITCH * 1.05)])
    for text in ("ffffffff", "gggggggg", "hhhhhhhh"):
        table.add_line([_span(text)])
    assert table.fixed_fonts() == frozenset()


def test_pieces_that_differ_only_in_digits_count_once() -> None:
    texts = [f"Aaaa {n} aa {n}{n}{n}" for n in range(10)]
    assert _table(texts).fixed_fonts() == frozenset()


def test_named_font_is_never_sampled() -> None:
    table = PitchTable(_named)
    for text in _distinct(8):
        table.add_line([_span(text, font="LiberationMono")])
    assert table.fixed_fonts() == frozenset()


def test_flagged_span_is_never_sampled() -> None:
    table = PitchTable(_named)
    for text in _distinct(8):
        table.add_line([_span(text, flags=1)])
    assert table.fixed_fonts() == frozenset()


def test_size_zero_is_never_sampled() -> None:
    table = PitchTable(_named)
    for text in _distinct(8):
        table.add_line([_span(text, size=0.0)])
    assert table.fixed_fonts() == frozenset()


def test_proportional_font_is_not_fixed() -> None:
    table = PitchTable(_named)
    for i, text in enumerate(_distinct(10)):
        table.add_line([_span(text, font="Body", pitch=0.4 + 0.03 * i)])
    assert table.fixed_fonts() == frozenset()


def test_mark_turns_fixed_lines_mono() -> None:
    table = _table(_distinct(6))
    lines = [_line(t) for t in _distinct(6)]
    assert table.mark([lines]) == 6
    assert all(line.mono for line in lines)
    assert lines[0].font == "F" and lines[0].text == "aaaaaaaa"  # only `mono` changes


def test_mark_works_across_pages_in_order() -> None:
    table = _table(_distinct(6))
    pages = [[_line(t) for t in _distinct(6)[:3]], [_line(t) for t in _distinct(6)[3:]]]
    assert table.mark(pages) == 6
    assert all(line.mono for page in pages for line in page)


def test_short_span_of_two_characters_keeps_the_line_fixed() -> None:
    table = _table(_distinct(5))
    table.add_line([_span("bbbbbbbb"), _span("->", font="Symbols")])
    lines = [_line(t) for t in _distinct(5)] + [_line("bbbbbbbb->")]
    assert table.mark([lines]) == 6


def test_three_characters_from_another_font_break_the_line() -> None:
    table = _table(_distinct(5))
    table.add_line([_span("bbbbbbbb"), _span("-->", font="Symbols")])
    lines = [_line(t) for t in _distinct(5)] + [_line("bbbbbbbb-->")]
    assert table.mark([lines]) == 5
    assert not lines[-1].mono


def test_short_span_is_measured_on_the_stripped_text() -> None:
    table = _table(_distinct(5))
    table.add_line([_span("bbbbbbbb"), _span(" ->  ", font="Symbols")])
    lines = [_line(t) for t in _distinct(5)] + [_line("bbbbbbbb ->")]
    assert table.mark([lines]) == 6


def test_named_span_does_not_break_a_fixed_line() -> None:
    table = _table(_distinct(5))
    table.add_line([_span("bbbbbbbb"), _span("word", font="CourierMono")])
    lines = [_line(t) for t in _distinct(5)] + [_line("bbbbbbbb word")]
    assert table.mark([lines]) == 6


def test_line_without_a_fixed_span_stays_text() -> None:
    table = _table(_distinct(5))
    table.add_line([_span("hi", font="Symbols"), _span("x", font="Other")])
    table.add_line([_span("some prose here", font="Body", pitch=0.5)])
    lines = [_line(t) for t in _distinct(5)] + [_line("hix"), _line("some prose here")]
    assert table.mark([lines]) == 5
    assert not lines[-1].mono and not lines[-2].mono


def test_prose_with_a_fixed_word_stays_text() -> None:
    table = _table(_distinct(5))
    table.add_line([_span("some prose around", font="Body", pitch=0.5), _span("bbbbbbbb")])
    lines = [_line(t) for t in _distinct(5)] + [_line("some prose around bbbbbbbb")]
    assert table.mark([lines]) == 5
    assert not lines[-1].mono


def test_line_that_is_already_mono_is_not_counted() -> None:
    table = _table(_distinct(5))
    lines = [_line(t, mono=(i == 0)) for i, t in enumerate(_distinct(5))]
    assert table.mark([lines]) == 4


def test_blank_line_stays_as_it_is() -> None:
    table = _table(_distinct(5))
    table.add_line([_span("   ")])
    lines = [_line(t) for t in _distinct(5)] + [_line("   ")]
    assert table.mark([lines]) == 5
    assert not lines[-1].mono


def test_font_that_is_not_fixed_changes_nothing() -> None:
    table = _table(_distinct(3))
    lines = [_line(t) for t in _distinct(3)]
    assert table.mark([lines]) == 0
    assert not any(line.mono for line in lines)


def test_mismatch_between_lines_and_calls_is_an_error() -> None:
    table = _table(_distinct(5))
    with pytest.raises(ValueError):
        table.mark([[_line("aaaaaaaa")]])
    with pytest.raises(ValueError):
        table.mark([[_line(t) for t in _distinct(6)]])
