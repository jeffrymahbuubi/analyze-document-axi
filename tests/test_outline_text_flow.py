"""Rule F of `fix-outline-heading-followups`: roman labels in a row are no outline headings.

Invented blocks only: body text of 10 points, heads in a bold sans of 9 points, figure labels in a
bold type of 7 points in another font name.
"""

import pytest

from analyze_document_axi.contracts import Block, BlockKind
from analyze_document_axi.structure.headings import (
    _is_flow_text,  # pyright: ignore[reportPrivateUsage]
    body_font,
    detect_headings,
    outline_levels,
)
from helpers import make_block

PARAGRAPH = "This is an ordinary paragraph of body text. " * 4
SANS = "FormataOTF-Bold"
ITALIC = "FormataOTF-Italic"
FIGURE = "Arial-BoldMT"
BODY = "TimesLTStd-Roman"


def styled(
    text: str,
    *,
    name: str = SANS,
    size: float = 9.0,
    bold: bool = True,
    kind: BlockKind = "text",
    mono: bool = False,
    furniture: str | None = None,
    order: int = 0,
) -> Block:
    block = make_block(
        1,
        order,
        text,
        kind=kind,
        size=size,
        bold=bold,
        mono=mono,
        furniture=furniture,  # type: ignore[arg-type]
    )
    block["font"]["name"] = name
    return block


def head(text: str) -> Block:
    return styled(text)


def sub(text: str) -> Block:
    return styled(text, name=ITALIC, bold=False)


def label(text: str) -> Block:
    """A figure label: bold, 7 points, one line, another font name."""
    return styled(text, name=FIGURE, size=7.0)


def para(count: int = 1) -> list[Block]:
    """Body paragraphs (10 points, body font) that separate two headings."""
    out: list[Block] = []
    for i in range(count):
        block = make_block(1, 50 + i, PARAGRAPH, size=10)
        block["font"]["name"] = BODY
        out.append(block)
    return out


def paper(*middle: Block) -> list[Block]:
    """Body paragraphs first, so that the body font and size are known (indices 0 to 3)."""
    return [*para(4), *middle]


def kinds(blocks: list[Block]) -> list[tuple[str, int | None]]:
    return [(b["kind"], b["level"]) for b in blocks]


def figure_in_roman_paper() -> list[Block]:
    """`I.`, three figure labels in a row, then `II.` and `III.` (index 4, 6 to 8, 10, 12)."""
    return paper(
        head("I. INTRODUCTION"),
        *para(),
        label("I. Input"),
        label("II. Model"),
        label("III. Output"),
        *para(),
        head("II. METHOD"),
        *para(),
        head("III. RESULTS"),
    )


def test_figure_labels_of_an_arabic_paper_are_no_headings() -> None:
    blocks = paper(
        head("1. INTRODUCTION"),
        *para(),
        label("I. Audio input"),
        label("II. Recognition"),
        label("one-line note on the figure"),
        label("III. Scoring"),
        head("2. METHOD"),
    )
    assert outline_levels(blocks, 10) == {}
    detect_headings(blocks)
    assert [b["kind"] for b in blocks[6:9]] == ["text"] * 3
    assert blocks[9]["kind"] == "text"


def test_figure_labels_inside_a_roman_numbered_paper() -> None:
    blocks = figure_in_roman_paper()
    assert outline_levels(blocks, 10) == {4: 1, 10: 1, 12: 1}
    assert detect_headings(blocks) == 3
    assert [blocks[i]["kind"] for i in (4, 10, 12)] == ["heading"] * 3
    assert [b["kind"] for b in blocks[6:9]] == ["text"] * 3


def test_figure_labels_between_the_second_and_third_heading() -> None:
    blocks = paper(
        head("I. INTRODUCTION"),
        *para(),
        head("II. METHOD"),
        *para(),
        label("I. Input"),
        label("II. Model"),
        label("III. Output"),
        *para(),
        head("III. RESULTS"),
    )
    assert outline_levels(blocks, 10) == {4: 1, 6: 1, 12: 1}
    detect_headings(blocks)
    assert [b["kind"] for b in blocks[8:11]] == ["text"] * 3


def test_small_text_does_not_separate() -> None:
    small = styled(PARAGRAPH * 1, name=BODY, size=8.0, bold=False)
    small["lines"] = 4
    blocks = paper(head("I. First"), small, head("II. Second"))
    assert outline_levels(blocks, 10) == {}


def test_body_text_between_two_labels_makes_them_headings() -> None:
    blocks = paper(head("I. First"), *para(), head("II. Second"))
    assert outline_levels(blocks, 10) == {4: 1, 6: 1}


@pytest.mark.parametrize(
    ("separator", "separates"),
    [
        (styled(PARAGRAPH * 2, name=BODY, size=12.0, bold=False), True),  # long and larger
        (styled(PARAGRAPH, name=BODY, size=10.0, bold=False, furniture="header"), False),
        (styled(PARAGRAPH, name="Courier", size=10.0, bold=False, mono=True), False),
        (styled("A heading block", name=BODY, size=10.0, bold=False, kind="heading"), False),
        (styled("   ", name=BODY, size=10.0, bold=False), False),
    ],
    ids=["long-larger-text", "furniture", "fixed-pitch", "heading-kind", "blank"],
)
def test_what_separates_two_labels(separator: Block, separates: bool) -> None:
    blocks = paper(head("I. First"), separator, head("II. Second"))
    levels = outline_levels(blocks, 10)
    assert (levels == {4: 1, 6: 1}) if separates else (levels == {})


def test_is_flow_text_reads_kind_size_and_candidates() -> None:
    blocks = paper()
    name = body_font(blocks, 10)
    assert _is_flow_text(blocks[0], 10, name)
    assert _is_flow_text(styled(PARAGRAPH * 2, name=BODY, size=12.0, bold=False), 10, name)
    assert not _is_flow_text(label("I. Input"), 10, name)  # smaller than the body
    assert not _is_flow_text(head("I. INTRODUCTION"), 10, name)  # smaller than the body
    assert not _is_flow_text(styled("II. METHOD", name=SANS, size=11.0), 10, name)  # a candidate


def test_numerals_that_do_not_follow_each_other() -> None:
    blocks = paper(
        head("I. INTRODUCTION"),
        *para(),
        head("II. METHOD"),
        head("IV. DISCUSSION"),
        *para(),
        head("III. RESULTS"),
    )
    levels = outline_levels(blocks, 10)
    assert levels == {4: 1, 6: 1, 9: 1}
    assert 7 not in levels


def test_list_items_in_the_letter_series_are_no_headings() -> None:
    letters = [sub(f"{chr(ord('A') + i)}. Topic {i}") for i in range(8)]  # A. to H.
    base = [head("I. INTRODUCTION"), *para(), head("II. METHOD"), *para(), *letters]
    both = paper(*base, sub("I. Item"), sub("II. Item"))
    levels = outline_levels(both, 10)
    assert sorted(levels) == [4, 6, *range(8, 16)]
    assert not {16, 17} & set(levels)  # the two items in a row take no part
    alone = paper(*base, sub("I. Item"))
    assert outline_levels(alone, 10)[16] == 2  # the ninth letter heading


def test_a_second_run_gives_the_same_result() -> None:
    blocks = figure_in_roman_paper()
    first = detect_headings(blocks)
    state = kinds(blocks)
    assert detect_headings(blocks) == first
    assert kinds(blocks) == state


def test_outline_levels_changes_nothing_and_repeats() -> None:
    blocks = figure_in_roman_paper()
    before = kinds(blocks)
    levels = outline_levels(blocks, 10)
    assert kinds(blocks) == before
    assert outline_levels(blocks, 10) == levels
    detect_headings(blocks)  # the headings were candidates, so they never were flow text
    assert outline_levels(blocks, 10) == levels
