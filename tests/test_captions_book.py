"""Captions by type family and the `Listing` label: scenarios of the fix-book-captions-listings-code
delta (pdf-indexing: label and style, the type family of the body text, what a caption names).

Blocks are built by hand with `make_block`; the font names are invented. Invented data only.
"""

from analyze_document_axi.contracts import Block
from analyze_document_axi.pdf.captions import body_family, caption_info, family
from helpers import make_block


def block(
    text: str, *, font: str = "Body", size: float = 8.0, bold: bool = False, mono: bool = False
) -> Block:
    made = make_block(1, 0, text, size=size, bold=bold, mono=mono)
    made["font"]["name"] = font
    return made


def code(text: str) -> Block:
    made = block(text, font="Mono", mono=True)
    made["kind"] = "code"
    return made


# ---- the type family -----------------------------------------------------------------------


def test_family_is_the_name_up_to_the_first_hyphen() -> None:
    assert family("Verdana") == "Verdana"
    assert family("Verdana-Bold") == "Verdana"
    assert family("Verdana-Italic") == "Verdana"
    assert family("Alpha-Beta-Gamma") == "Alpha"


# ---- scenarios: The type family of the body text -------------------------------------------


def test_weights_of_one_family() -> None:
    blocks = [
        block("a" * 100, font="Verdana"),
        block("b" * 30, font="Verdana-Italic"),
        block("c" * 40, font="FranklinGothic-Medium"),
    ]
    assert body_family(blocks, 8.0) == "Verdana"


def test_code_does_not_count() -> None:
    blocks = [
        block("a" * 100, font="Verdana"),
        code("x" * 500),
        block("y" * 300, font="Fixed", mono=True),
    ]
    assert body_family(blocks, 8.0) == "Verdana"


def test_only_blocks_at_the_body_size_count() -> None:
    blocks = [block("a" * 50, font="Verdana"), block("b" * 400, font="Large", size=14.0)]
    assert body_family(blocks, 8.0) == "Verdana"


def test_a_tie_goes_to_the_first_family_seen() -> None:
    blocks = [block("a" * 10, font="First"), block("b" * 10, font="Second")]
    assert body_family(blocks, 8.0) == "First"


def test_no_body_size_or_no_counted_block_gives_no_family() -> None:
    assert body_family([block("a" * 10)], None) is None
    assert body_family([code("x" * 10), block("b" * 10, size=14.0)], 8.0) is None
    assert body_family([], 8.0) is None


# ---- scenarios: Captions are recognised by label and style ---------------------------------


def test_caption_in_another_type_family_at_the_body_size() -> None:
    caption = block("Figure 2.4 A weight histogram", font="FranklinGothic-Demi")
    assert caption["font"]["bold"] is False
    info = caption_info(caption, 8.0, "Verdana")
    assert info is not None
    assert info["type"] == "figure"


def test_italic_of_the_body_family_stays_text() -> None:
    block_ = block("Figure 2.4 shows the histogram", font="Verdana-Italic")
    assert caption_info(block_, 8.0, "Verdana") is None


def test_without_a_body_family_no_block_is_a_caption_by_family() -> None:
    caption = block("Figure 2.4 A weight histogram", font="FranklinGothic-Demi")
    assert caption_info(caption, 8.0, None) is None
    assert caption_info(caption, 8.0) is None


def test_two_arguments_behave_as_before() -> None:
    bold = block("Figure 1.2 The timeline since 2019", size=11, bold=True)
    assert caption_info(bold, 15) is not None
    assert caption_info(block("Figure 5.1 shows a stack diagram for"), 8.0) is None
    assert caption_info(block("Figure 3: Fine tuning."), 8.0) is not None


def test_listing_caption_in_bold() -> None:
    info = caption_info(block("Listing 3.2 Loading the model", bold=True), 8.0)
    assert info is not None
    assert info["type"] == "listing"


def test_sentence_that_starts_with_a_listing_reference() -> None:
    assert (
        caption_info(block("Listing 3.2 loads the model and", font="Verdana"), 8.0, "Verdana")
        is None
    )


def test_listing_caption_in_another_family() -> None:
    caption = block("Listing 9.1 A9", font="Demi-Regular")
    assert caption_info(caption, 8.0, "Body") is not None


def test_tiny_text_is_no_caption_even_in_another_family() -> None:
    tiny = block("Listing 1.1 Lorem ipsum", font="Other", size=4.0)
    assert caption_info(tiny, 8.0, "Body") is None


def test_label_in_another_family_inside_a_paragraph() -> None:
    made = make_block(1, 0, "A first line of the paragraph\nFigure 9.5 shows a comparison")
    made["font"]["name"] = "Other"
    assert caption_info(made, 8.0, "Body") is None


# ---- scenarios: A caption block records what it names --------------------------------------


def test_listing_caption_records_type_name_and_number() -> None:
    text = "Listing 3.2: Loading the model"
    info = caption_info(block(text), 8.0)
    assert info is not None
    assert (info["type"], info["name"], info["number"]) == ("listing", "Listing 3.2", "3.2")
    assert info["target"] is None and info["target_page"] is None


def test_capitals_label_is_a_listing() -> None:
    info = caption_info(block("LISTING 4: Loading"), 8.0)
    assert info is not None
    assert (info["type"], info["name"]) == ("listing", "LISTING 4")


def test_table_and_figure_types_stay() -> None:
    table = caption_info(block("Table 2: Results on GLUE."), 8.0)
    figure = caption_info(block("Figure B.1: The cost of a hashtable add."), 8.0)
    assert table is not None and table["type"] == "table" and table["name"] == "Table 2"
    assert figure is not None and figure["type"] == "figure" and figure["number"] == "B.1"


def test_continued_prefix_stays_for_tables_only() -> None:
    assert caption_info(block("continued Table 2: Results"), 8.0) is not None
    assert caption_info(block("continued Listing 2: Results"), 8.0) is None
