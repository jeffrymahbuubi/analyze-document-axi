"""Empty lines of a code block are counted in line pitches (change fix-code-blank-lines, U1).

Hand-built lines go through `form_blocks`; one drawn PDF goes through `extract_pdf` and
`index_pdf`. All text is invented.
"""

from collections.abc import Sequence
from pathlib import Path

from analyze_document_axi.contracts import Block
from analyze_document_axi.pdf import extract_pdf
from analyze_document_axi.pdf.blocks import (
    MAX_PITCH,
    MIN_STEP,
    PITCH_BAND,
    _line_pitch,  # pyright: ignore[reportPrivateUsage]
    form_blocks,
)
from analyze_document_axi.pdf.reader import RawLine
from analyze_document_axi.pipeline import index_pdf
from helpers import Text, make_pdf

SHA = "cd" * 32
CHAR = 6.0


def code_line(
    text: str,
    top: float,
    *,
    height: float = 10.0,
    x0: float = 72.0,
    group: int = 0,
    rebuilt: bool = False,
) -> RawLine:
    box = (x0, top, x0 + CHAR * len(text), top + height)
    return RawLine(text, box, "Courier", 10.0, False, True, group, rebuilt)


def stack(
    tops: Sequence[float], *, height: float = 10.0, texts: Sequence[str] | None = None
) -> list[RawLine]:
    names = texts or [f"a{i} = {i}" for i in range(len(tops))]
    return [code_line(name, top, height=height) for name, top in zip(names, tops, strict=True)]


def code_block(lines: Sequence[RawLine]) -> Block:
    (block,) = form_blocks(1, lines, SHA)
    assert block["kind"] == "code"
    return block


def rows(block: Block) -> list[str]:
    return block["text"].split("\n")


def empty_positions(block: Block) -> list[int]:
    return [i for i, row in enumerate(rows(block)) if not row.strip()]


def test_constants_are_frozen() -> None:
    assert (MIN_STEP, MAX_PITCH, PITCH_BAND) == (0.5, 2.0, 1.5)


# --- requirement 1: empty lines are counted in line pitches ------------------------------------


def test_widely_spaced_listing_has_no_empty_line() -> None:
    block = code_block(stack([100, 116, 132, 148, 164]))
    assert block["lines"] == 5
    assert empty_positions(block) == []


def test_empty_line_in_a_widely_spaced_listing() -> None:
    block = code_block(stack([100, 116, 132, 164, 180]))
    assert block["lines"] == 6
    assert empty_positions(block) == [3]


def test_two_empty_lines() -> None:
    block = code_block(stack([100, 116, 164, 180]))
    assert empty_positions(block) == [2, 3]


def test_tightly_spaced_listing() -> None:
    block = code_block(stack([100, 112, 124, 148, 160], height=12.5))
    assert empty_positions(block) == [3]


def test_most_steps_hold_an_empty_line() -> None:
    block = code_block(stack([100, 112, 136, 160, 184]))
    assert rows(block)[1:2] == ["a1 = 1"]
    assert empty_positions(block) == [2, 4, 6]
    assert block["lines"] == 8


def test_uneven_line_heights_give_no_empty_line() -> None:
    # steps 12.7, 11.4, 14.0, 12.7: the tall line shortens one step and lengthens the next
    tops = [100.0, 112.7, 124.1, 138.1, 150.8]
    block = code_block(stack(tops, height=9.0))
    assert empty_positions(block) == []


def test_a_step_under_half_a_line_height_is_not_the_pitch() -> None:
    tops = [100, 112, 116, 128, 140]
    lines = stack(tops)
    assert _line_pitch(lines, 10.0) == 12.0
    assert empty_positions(code_block(lines)) == []


# --- requirement 2: no single line pitch -------------------------------------------------------


def test_two_lines_far_apart() -> None:
    lines = stack([100, 136], height=12.5)
    assert _line_pitch(lines, 12.5) is None
    assert empty_positions(code_block(lines)) == [1, 2]


def test_two_lines_one_pitch_apart() -> None:
    block = code_block(stack([100, 116]))
    assert empty_positions(block) == []


def test_every_step_holds_an_empty_line() -> None:
    lines = stack([100, 127, 154], height=12.0)
    assert _line_pitch(lines, 12.0) is None
    assert empty_positions(code_block(lines)) == [1, 3]


# --- requirement 3: the rebuilt mark ------------------------------------------------------------


def test_spaced_listing_without_an_empty_line_is_text_layer() -> None:
    texts = ["def f():", "    return 1", "    # c", "x = f()"]
    lines = [code_line(text, 100 + 16 * i) for i, text in enumerate(texts)]
    block = code_block(lines)
    assert block["whitespace"] == "text-layer"
    assert rows(block) == texts


def test_spaced_listing_with_an_empty_line_is_geometry() -> None:
    texts = ["def f():", "    return 1", "    # c", "x = f()"]
    tops = [100, 116, 132, 164]
    block = code_block([code_line(t, y) for t, y in zip(texts, tops, strict=True)])
    assert block["whitespace"] == "geometry"
    assert empty_positions(block) == [3]


def test_a_joined_line_keeps_the_mark_geometry() -> None:
    lines = stack([100, 116, 132])
    lines[1] = code_line("a1 = 1", 116, rebuilt=True)
    block = code_block(lines)
    assert empty_positions(block) == []
    assert block["whitespace"] == "geometry"


# --- constants from both sides ------------------------------------------------------------------


def test_max_pitch_from_both_sides() -> None:
    below = code_block(stack([100.0, 119.9]))
    assert empty_positions(below) == []
    at = code_block(stack([100.0, 120.0]))
    assert empty_positions(at) == [1]


def test_pitch_band_from_both_sides() -> None:
    inside = code_block(stack([100.0, 110.0, 125.0]))
    assert empty_positions(inside) == []
    assert _line_pitch(stack([100.0, 110.0, 125.0]), 10.0) == 12.5
    outside = stack([100.0, 110.0, 125.1])
    assert _line_pitch(outside, 10.0) == 10.0
    assert empty_positions(code_block(outside)) == [2]


def test_min_step_from_both_sides() -> None:
    block = code_block(stack([100, 104, 116, 140]))
    assert empty_positions(block) == [3]
    assert block["lines"] == 5


def test_a_line_above_the_line_before_it_gives_no_empty_line() -> None:
    block = code_block(stack([100, 116, 110, 126]))
    assert empty_positions(block) == []


def test_a_one_line_block() -> None:
    lines = stack([100])
    assert _line_pitch(lines, 10.0) is None
    assert code_block(lines)["text"] == "a0 = 0"


# --- indentation and merged runs ----------------------------------------------------------------


def test_indentation_does_not_depend_on_the_spacing() -> None:
    texts = ["a = 1", "b = 2", "c = 3"]
    xs = [72.0, 72.0 + 4 * CHAR, 72.0 + 8 * CHAR]

    def build(step: float) -> Block:
        lines = [
            code_line(text, 100 + step * i, x0=x)
            for i, (text, x) in enumerate(zip(texts, xs, strict=True))
        ]
        return code_block(lines)

    wide, tight = build(16.0), build(11.0)
    assert rows(wide) == rows(tight)
    assert rows(wide) == ["a = 1", "    b = 2", "        c = 3"]


def test_two_merged_runs_count_in_pitches() -> None:
    first = [code_line("a = 1", 100, group=0), code_line("b = 2", 116, group=0)]
    second = [code_line("c = 3", 148, group=1), code_line("d = 4", 164, group=1)]
    block = code_block(first + second)
    assert empty_positions(block) == [2]
    assert block["lines"] == 5


# --- through drawn PDFs -------------------------------------------------------------------------


def drawn_listing(path: Path) -> Path:
    baselines = [100, 116, 132, 164, 180]
    runs = [Text(72, y, f"a{i} = {i}", "cour", 8) for i, y in enumerate(baselines)]
    return make_pdf(path, [runs])


def test_drawn_pdf_through_extract_pdf(tmp_path: Path) -> None:
    ext = extract_pdf(drawn_listing(tmp_path / "w.pdf"), SHA)
    (block,) = ext.blocks
    assert block["kind"] == "code"
    assert block["text"] == "a0 = 0\na1 = 1\na2 = 2\n\na3 = 3\na4 = 4"
    assert block["lines"] == 6
    assert block["whitespace"] == "geometry"


def test_drawn_pdf_through_index_pdf(tmp_path: Path, home: Path) -> None:
    job, _, _ = index_pdf(drawn_listing(tmp_path / "w.pdf"))
    (block,) = [b for b in job.blocks() if b["kind"] == "code"]
    assert block["lines"] == 6
    assert block["text"].count("\n\n") == 1
