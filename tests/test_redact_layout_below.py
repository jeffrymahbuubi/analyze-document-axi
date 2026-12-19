"""A value in the block below its label (rule R1 of the layout rules).

Blocks are built by hand with their boxes: one block per row, top to bottom, left edge 72, font
size 10, a box height of 1.3 font sizes per line and 0.6 font sizes between two boxes, unless a
test says otherwise. `found` is every span the rules give, as (type, text) in block order. Every
name and number is invented.
"""

import pytest

from analyze_document_axi.contracts import Block
from analyze_document_axi.redact.apply import redact_artifacts
from analyze_document_axi.redact.layout import beside_of, boxes, fits_under, under
from analyze_document_axi.redact.resolve import resolve
from analyze_document_axi.redact.rules import RulesDetector
from analyze_document_axi.redact.units import units_of
from helpers import make_block

LEFT = 72.0
SIZE = 10.0
TAB = "\t"


def stack(*texts: str, x: float = LEFT, size: float = SIZE, gap_em: float = 0.6) -> list[Block]:
    """Blocks one under the other at one left edge; `texts` hold the lines of a block with `\\n`."""
    blocks: list[Block] = []
    top = 100.0
    for order, text in enumerate(texts):
        height = 1.3 * size * (text.count("\n") + 1)
        blocks.append(make_block(1, order, text, bbox=(x, top, x + 240, top + height), size=size))
        top += height + gap_em * size
    return blocks


def pair(
    label: str,
    value: str,
    *,
    label_size: float = SIZE,
    value_size: float = SIZE,
    gap_em: float = 0.6,
    value_x: float = LEFT,
    value_page: int = 1,
) -> list[Block]:
    """A label block and the block below it, with the distances of one test set apart."""
    height = 1.3 * label_size * (label.count("\n") + 1)
    below = 100.0 + height + gap_em * label_size
    value_height = 1.3 * value_size * (value.count("\n") + 1)
    return [
        make_block(1, 0, label, bbox=(LEFT, 100, LEFT + 120, 100 + height), size=label_size),
        make_block(
            value_page,
            1,
            value,
            bbox=(value_x, below, value_x + 240, below + value_height),
            size=value_size,
        ),
    ]


def found(blocks: list[Block]) -> list[tuple[str, str]]:
    units = units_of(blocks, [])
    spans = RulesDetector().detect(units)
    return [
        (s.type, unit.text[s.start : s.end])
        for unit, found in zip(units, spans, strict=True)
        for s in found
    ]


def redacted(blocks: list[Block]) -> list[str]:
    units = units_of(blocks, [])
    entities = resolve(units, RulesDetector().detect(units))
    return [block["text"] for block in redact_artifacts(blocks, [], entities)[0]]


# --- a value below a label: what is replaced --------------------------------------------------


def test_name_label_and_name_in_two_blocks() -> None:
    blocks = pair("Nama Lengkap", "Siti Rahmawati")
    assert found(blocks) == [("PERSON", "Siti Rahmawati")]
    assert redacted(blocks) == ["Nama Lengkap", "<PERSON_1>"]


def test_party_label_with_a_colon_above_its_value() -> None:
    blocks = pair("Bill to:", "Jonathan Pryce-Adeyemi")
    assert found(blocks) == [("PERSON", "Jonathan Pryce-Adeyemi")]
    assert redacted(blocks) == ["Bill to:", "<PERSON_1>"]


def test_label_and_value_in_two_blocks_give_the_value_a_label_line() -> None:
    blocks = pair("Account Holder", "Jane Sample")
    assert beside_of(blocks) == {1: ("Account Holder",)}
    assert redacted(blocks) == ["Account Holder", "<PERSON_1>"]


def test_a_party_label_without_a_colon_that_is_not_a_bare_role() -> None:
    assert found(pair("Ship to", "Hannah Sample")) == [("PERSON", "Hannah Sample")]
    assert found(pair("Bill to:", "Jane Q. Sample")) == [("PERSON", "Jane Q. Sample")]


def test_name_label_with_a_value_a_little_indented() -> None:
    assert found(pair("Patient name:", "Robert Sample", value_x=76)) == [
        ("PERSON", "Robert Sample")
    ]


def test_the_label_may_end_a_block_of_several_lines() -> None:
    blocks = stack("FORMULIR CONTOH\nNama Lengkap", "Rina Teladan")
    assert found(blocks) == [("PERSON", "Rina Teladan")]


def test_address_line_below_an_address_label() -> None:
    blocks = pair("Address:", "14 Sample Lane, Apt 2, Exampleton 40112")
    assert found(blocks) == [("ADDRESS", "14 Sample Lane, Apt 2, Exampleton 40112")]


def test_address_label_above_an_address_of_three_lines() -> None:
    lines = [
        "Perumahan Contoh Indah Blok C2 No. 7",
        "Kel. Teladan, Kec. Misal",
        "Bandung 40123",
    ]
    blocks = pair("Alamat Rumah", "\n".join(lines))
    assert found(blocks) == [("ADDRESS", line) for line in lines]
    assert redacted(blocks) == ["Alamat Rumah", "<ADDRESS_1>\n<ADDRESS_2>\n<ADDRESS_3>"]


def test_account_and_birth_below_their_labels() -> None:
    assert found(pair("Nomor Rekening", "1234567890")) == [("ACCOUNT", "1234567890")]
    assert found(pair("Date of Birth", "14 March 1988")) == [("BIRTH", "14 March 1988")]


# --- a value below a label: what is kept ------------------------------------------------------


def test_a_heading_above_a_paragraph_of_four_lines() -> None:
    lines = ["Our policy is that every", "customer keeps a record", "for their own use", "and"]
    assert found(pair("Address", "\n".join(lines))) == []
    first = "12 Sample Road, Exampleton 40112"
    assert found(pair("Address", first)) == [("ADDRESS", first)]
    assert found(pair("Address", "\n".join([first, *lines[:2]]))) == [("ADDRESS", first)]
    assert found(pair("Address", "\n".join([first, *lines[:3]]))) == []


def test_a_label_set_larger_than_the_text_below_is_a_heading() -> None:
    assert found(pair("Address", "12 Sample Road, Exampleton 40112", label_size=14)) == []
    assert found(pair("Address", "12 Sample Road, Exampleton 40112", value_size=7.5)) == []
    assert found(pair("Address", "12 Sample Road, Exampleton 40112", value_size=9)) != []


def test_a_sentence_below_an_address_heading() -> None:
    assert found(pair("Address", "Each customer has 2 addresses on file with us today")) == []


def test_a_line_of_more_than_64_characters() -> None:
    long_name = (
        "Jane Sample And Sons Trading Company Of The Northern Example Territories Incorporated"
    )
    assert len(long_name) > 64
    assert found(pair("Name", long_name)) == []


def test_the_block_below_is_a_label() -> None:
    assert found(stack("Nama Lengkap", "Alamat Rumah", "Nomor Rekening")) == []


def test_a_colon_in_the_line_below() -> None:
    assert found(pair("Bill to:", "Payment terms: Net 30")) == []


def test_an_organisation_or_a_heading_word_is_no_value() -> None:
    assert found(pair("Bill to:", "Northwind Traders Ltd")) == []
    assert found(pair("Account holder:", "Order Date")) == []


def test_the_value_block_is_too_far_in_another_column_or_on_another_page() -> None:
    assert found(pair("Bill to:", "Jane Sample", gap_em=2.0)) == []
    assert found(pair("Bill to:", "Jane Sample", value_x=272)) == []
    assert found(pair("Bill to:", "Jane Sample", value_x=300)) == []
    assert found(pair("Bill to:", "Jane Sample", value_page=2)) == []


def test_a_gap_of_one_font_size_is_still_close() -> None:
    assert found(pair("Bill to:", "Jane Sample", gap_em=0.9)) == [("PERSON", "Jane Sample")]
    assert found(pair("Bill to:", "Jane Sample", gap_em=1.1)) == []


def test_a_one_word_role_label_without_a_colon_reaches_no_other_block() -> None:
    assert found(pair("From", "Kuala Lumpur")) == []
    assert found(pair("From", "Jane Sample")) == []


def test_a_number_of_another_kind_below_a_number_label() -> None:
    assert found(pair("Account No", "2026")) == []
    assert found(pair("Nomor Rekening", "12/03/2026")) == []
    assert found(pair("No. Rekening", "1.250.000,00")) == []
    assert found(pair("Customer ID", "Pending")) == []


def test_birth_data_needs_a_date() -> None:
    assert found(pair("Tanggal Lahir", "Page 3")) == []


def test_an_address_needs_two_words_apart_from_the_number() -> None:
    assert found(pair("Alamat", "12 March 2026")) == []


def test_a_single_word_below_a_name_label() -> None:
    assert found(pair("Name", "Overview")) == []


def test_a_column_gap_in_the_line_below() -> None:
    assert found(pair("Name", f"Widget{TAB}2{TAB}10.00")) == []


def test_a_name_label_above_a_label_gives_no_name_to_the_next_block() -> None:
    assert found(stack("Nama", "Email", "Budi Contoh")) == []


# --- the pieces --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "text", "fits"),
    [
        ("PERSON", "Jane Sample", True),
        ("PERSON", "Jane", False),
        ("PERSON", "Jane Sample, Exampleton", False),
        ("ADDRESS", "52 Sample Street, Exampleton 0110", True),
        ("ADDRESS", "Sample Street", False),
        ("ADDRESS", "52 samples of the street today", False),
        ("BIRTH", "03/11/1985", True),
        ("BIRTH", "Cianjur pada 3 Mei 2009", True),
        ("BIRTH", "Born in Exampleton", False),
        ("ID", "KC-2271", True),
        ("ID", "KC-1", False),
        ("ACCOUNT", "60418833", True),
        ("ACCOUNT", "6041", False),
        ("PERSON", "", False),
    ],
)
def test_the_shape_of_a_value_below_a_label(kind: str, text: str, fits: bool) -> None:
    assert fits_under(kind, text) is fits  # type: ignore[arg-type]


def test_under_gives_the_nearest_block_that_starts_at_the_same_edge() -> None:
    blocks = stack("Nama", "Jane Sample", "Budi Contoh")
    placed = boxes(blocks)
    first = under(placed[0], placed)
    assert first is not None and first.index == 1
    last = under(placed[2], placed)
    assert last is None


def test_a_block_without_a_box_gives_nothing() -> None:
    blocks = pair("Nama Lengkap", "Siti Rahmawati")
    for block in blocks:
        block["bbox"] = []
    assert boxes(blocks) == {}
    assert beside_of(blocks) == {}
    assert found(blocks) == []
