"""Roman table numbers (rule C1) and mentions of a caption label (rule C5).

Blocks are built by hand with `make_block`; invented data only.
"""

from analyze_document_axi.contracts import Block
from analyze_document_axi.pdf.captions import caption_info, mentions
from analyze_document_axi.pdf.table_hrules import TABLE_LABEL
from helpers import make_block


def block(order: int, line: str, *, size: float = 10, bold: bool = False, name: str = "") -> Block:
    out = make_block(1, order, line, size=size, bold=bold, bbox=(72, 100 + 20 * order, 360, 112))
    if name:
        out["font"]["name"] = name
    return out


# ---- scenarios: Roman numbers in table captions ----------------------------------------------


def test_roman_table_number() -> None:
    caption = block(0, "TABLE II\nPARAMETER VALUES", size=7, name="Sans-SmallCaps")
    info = caption_info(caption, 10, "Serif")
    assert info is not None
    assert (info["type"], info["name"], info["number"]) == ("table", "TABLE II", "II")


def test_roman_numeral_after_a_figure_label() -> None:
    assert caption_info(block(0, "Figure II The second stage", bold=True), 10) is None
    assert caption_info(block(0, "Listing IV The loop", bold=True), 10) is None


def test_word_that_starts_with_roman_letters() -> None:
    assert caption_info(block(0, "Table Values for the run", bold=True), 10) is None
    assert caption_info(block(0, "Table Xylem counts", bold=True), 10) is None


def test_roman_number_with_punctuation_and_mixed_case_label() -> None:
    info = caption_info(block(0, "Table IV: Settings."), 10)
    assert info is not None and info["number"] == "IV"
    assert caption_info(block(0, "TABLE XL. Limits", size=8), 10) is not None


def test_table_label_of_the_rule_finder_takes_roman_numbers() -> None:
    assert TABLE_LABEL.match("TABLE II") and TABLE_LABEL.match("Table X. Limits")
    assert not TABLE_LABEL.match("Table Values") and not TABLE_LABEL.match("Table IIa")
    assert not TABLE_LABEL.match("Figure II")


# ---- scenarios: A sentence that repeats a caption label is no caption ------------------------


def test_sentence_about_a_table() -> None:
    caption = block(0, "TABLE 2. Summary of techniques.", size=7, name="Sans-Regular")
    sentence = block(1, "Table 2. summarizes few approaches", name="Serif-Roman")
    assert mentions([caption, sentence], 10, "Serif") == {sentence["id"]}


def test_only_the_body_font_block_exists() -> None:
    only = block(0, "Figure 3: Fine tuning for classification.")
    assert mentions([only], 10, None) == set()


def test_two_captions_in_a_caption_font() -> None:
    first = block(0, "Table 4.", bold=True)
    second = block(1, "Table 4 (continued)", bold=True)
    assert mentions([first, second], 10, None) == set()


def test_other_number_or_type_is_no_twin() -> None:
    caption = block(0, "TABLE 2. Summary.", size=7)
    other = block(1, "Table 3. summarizes few approaches")
    figure = block(2, "Figure 2. shows a stack")
    assert mentions([caption, other, figure], 10, None) == set()


def test_caption_font_by_family_or_size() -> None:
    sans = block(0, "Figure 1. Overview.", name="Sans-Regular")
    small = block(1, "Table 5. Limits.", size=8)
    twin_fig = block(2, "Figure 1. is shown", name="Serif-Roman")
    twin_tab = block(3, "Table 5. lists the limits", name="Serif-Roman")
    found = mentions([sans, small, twin_fig, twin_tab], 10, "Serif")
    assert found == {twin_fig["id"], twin_tab["id"]}


def test_empty_without_a_body_size_or_a_mixed_group() -> None:
    caption = block(0, "TABLE 2. Summary.", size=7)
    sentence = block(1, "Table 2. summarizes few approaches")
    assert mentions([caption, sentence], None, None) == set()
    assert mentions([sentence, block(2, "Table 2. also shows")], 10, None) == set()
    assert mentions([], 10, None) == set()
