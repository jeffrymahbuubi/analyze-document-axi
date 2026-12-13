"""Captions (rule C) and the table they name (rule T): scenarios of the pdf-indexing delta.

Blocks are built by hand with `make_block`; the body size is passed in as the structure pass
would compute it. Invented data only.
"""

from collections.abc import Sequence

import pytest

from analyze_document_axi.contracts import Block
from analyze_document_axi.pdf.captions import MIN_CAPTION_SIZE, caption_info, link_tables
from analyze_document_axi.pdf.figure_regions import MAX_GAP
from helpers import make_block


def text(line: str, *, size: float = 10, bold: bool = False, rest: str = "") -> Block:
    return make_block(1, 0, line + rest, size=size, bold=bold)


def marked(blocks: Sequence[Block], body: float | None = 10) -> list[Block]:
    """Blocks of one page after rule C, as `add_figures` hands them to rule T."""
    out: list[Block] = []
    for block in blocks:
        copy = block.copy()
        info = caption_info(copy, body)
        if info is not None:
            copy["kind"], copy["caption"] = "caption", info
        out.append(copy)
    return out


# ---- scenarios: Captions are recognised by label and style --------------------------------------


def test_caption_with_a_colon() -> None:
    info = caption_info(text("Figure 3: Fine tuning for classification."), 10)
    assert info is not None
    assert info["type"] == "figure"


def test_caption_without_punctuation_in_a_caption_font() -> None:
    block = text("Figure 1.2 The timeline since 2019", size=11, bold=True)
    assert caption_info(block, 15) is not None


def test_sentence_that_starts_with_a_figure_reference() -> None:
    assert caption_info(text("Figure 5.1 shows a stack diagram for"), 10) is None


def test_tiny_text_inside_a_picture() -> None:
    block = text("Table 1. Lorem ipsum", size=4)
    assert MIN_CAPTION_SIZE * 10 > 4
    assert caption_info(block, 10) is None


def test_word_without_a_number() -> None:
    assert caption_info(text("Table\t5.6%"), 10) is None
    assert caption_info(text("Table 5.6%"), 10) is None


def test_label_inside_a_paragraph() -> None:
    block = make_block(1, 0, "A first line of the paragraph\nFigure 9.5 shows a comparison")
    assert caption_info(block, 10) is None


@pytest.mark.parametrize(
    "line",
    [
        "Fig. 3.",
        "FIGURE 2 |",
        "Table A1 \u2014 Counts",
        "Table A1 \u2013 Counts",
        "Figure 4",
        "TABLE 7: Results",
        "Figure S3. Extra",
    ],
)
def test_strong_labels_are_captions_in_the_body_font(line: str) -> None:
    assert caption_info(text(line), 10) is not None


@pytest.mark.parametrize(
    "line", ["Figure 3a shows", "Table 2, however", "Figure 3a: odd", "Table 2s"]
)
def test_anything_else_after_the_number_is_no_caption(line: str) -> None:
    assert caption_info(text(line, bold=True), 10) is None


def test_weak_label_needs_a_bold_or_other_size_font() -> None:
    line = "Figure 1.2 The timeline"
    assert caption_info(text(line), 10) is None
    assert caption_info(text(line, bold=True), 10) is not None
    assert caption_info(text(line, size=8), 10) is not None
    assert caption_info(text(line, size=10.2), 10) is None  # rounds to the body size


def test_without_a_body_size_a_size_is_no_caption_font() -> None:
    assert caption_info(text("Figure 1.2 The timeline", size=8), None) is None
    assert caption_info(text("Figure 1.2 The timeline", bold=True), None) is not None
    assert caption_info(text("Figure 1: The timeline"), None) is not None


def test_only_text_blocks_are_candidates() -> None:
    block = make_block(1, 0, "Figure 3: Listing", kind="code")
    assert caption_info(block, 10) is None
    assert caption_info(make_block(1, 0, "Figure 3: Heading", kind="heading"), 10) is None


# ---- scenarios: A caption block records what it names -------------------------------------------


def test_figure_caption_record() -> None:
    block = text("Figure 3: Fine tuning for classification.")
    info = caption_info(block, 10)
    assert info == {
        "type": "figure",
        "name": "Figure 3",
        "number": "3",
        "target": None,
        "target_page": None,
    }
    assert block["text"] == "Figure 3: Fine tuning for classification."


def test_table_caption_record() -> None:
    info = caption_info(text("Table 2: Results on GLUE."), 10)
    assert info is not None
    assert (info["type"], info["name"]) == ("table", "Table 2")


def test_appendix_figure_number() -> None:
    info = caption_info(text("Figure B.1: The cost of a hashtable add."), 10)
    assert info is not None
    assert (info["number"], info["name"]) == ("B.1", "Figure B.1")


def test_name_keeps_the_word_as_written() -> None:
    info = caption_info(text("Fig. 3."), 10)
    assert info is not None
    assert info["name"] == "Fig. 3"
    info = caption_info(text("TABLE 4: Counts"), 10)
    assert info is not None
    assert (info["type"], info["name"]) == ("table", "TABLE 4")


def test_bold_caption_at_body_size() -> None:
    block = text("Figure 4: Overview", bold=True)
    assert block["kind"] == "text"
    assert marked([block])[0]["kind"] == "caption"


def test_caption_check_does_not_change_the_block() -> None:
    block = text("Figure 3: x")
    caption_info(block, 10)
    assert block["kind"] == "text"
    assert "caption" not in block


# ---- scenarios: Table captions are linked to table blocks ---------------------------------------


def table(order: int, box: tuple[float, float, float, float]) -> Block:
    return make_block(1, order, "a  b", kind="table", bbox=box)


def caption_at(order: int, line: str, box: tuple[float, float, float, float]) -> Block:
    return make_block(1, order, line, bbox=box)


def test_caption_below_its_table() -> None:
    blocks = marked(
        [
            table(0, (72, 100, 360, 151)),
            caption_at(1, "Table 2: Results on GLUE.", (72, 160, 360, 172)),
        ]
    )
    assert link_tables(blocks) == {1: 0}


def test_caption_above_its_table() -> None:
    blocks = marked(
        [
            caption_at(0, "Table 2: Results", (72, 100, 360, 112)),
            table(1, (72, 120, 360, 200)),
        ]
    )
    assert link_tables(blocks) == {0: 1}


def test_table_that_was_not_recognised() -> None:
    blocks = marked(
        [
            make_block(1, 0, "x  y", bbox=(72, 100, 360, 151)),
            caption_at(1, "Table 9: Example summaries", (72, 160, 360, 172)),
        ]
    )
    assert link_tables(blocks) == {}


def test_caption_between_two_tables_names_the_nearer_one() -> None:
    blocks = marked(
        [
            table(0, (72, 100, 360, 150)),
            caption_at(1, "Table 1: Between", (72, 170, 360, 182)),
            table(2, (72, 190, 360, 250)),
        ]
    )
    assert link_tables(blocks) == {1: 2}


def test_a_tie_goes_to_the_first_in_block_order() -> None:
    blocks = marked(
        [
            table(0, (72, 100, 360, 150)),
            caption_at(1, "Table 1: Between", (72, 160, 360, 172)),
            table(2, (72, 182, 360, 250)),
        ]
    )
    assert link_tables(blocks) == {1: 0}


def test_two_captions_never_name_the_same_table() -> None:
    blocks = marked(
        [
            caption_at(0, "Table 1: First", (72, 90, 360, 102)),
            table(1, (72, 110, 360, 160)),
            caption_at(2, "Table 2: Second", (72, 170, 360, 182)),
        ]
    )
    links = link_tables(blocks)
    assert links == {0: 1}  # the second caption finds no free table


def test_table_gap_limits() -> None:
    far = marked(
        [
            table(0, (72, 100, 360, 150)),
            caption_at(1, "Table 1: Far", (72, 150 + MAX_GAP + 1, 360, 212)),
        ]
    )
    assert link_tables(far) == {}
    near = marked(
        [
            table(0, (72, 100, 360, 150)),
            caption_at(1, "Table 1: Near", (72, 150 + MAX_GAP, 360, 212)),
        ]
    )
    assert link_tables(near) == {1: 0}


def test_table_must_overlap_the_caption_horizontally() -> None:
    blocks = marked(
        [
            table(0, (72, 100, 200, 150)),
            caption_at(1, "Table 1: Aside", (200, 160, 360, 172)),
        ]
    )
    assert link_tables(blocks) == {}


def test_figure_captions_name_no_table() -> None:
    blocks = marked(
        [
            table(0, (72, 100, 360, 150)),
            caption_at(1, "Figure 1: A figure", (72, 160, 360, 172)),
        ]
    )
    assert link_tables(blocks) == {}
