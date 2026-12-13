"""A label beside or above its value (add-redaction, rule R1): the layout and the rules on it.

Blocks are built by hand with their boxes; one line of a block of `n` lines has its centre at
`y0 + (j + 0.5) * (y1 - y0) / n`. Every name and number is invented.
"""

from analyze_document_axi.contracts import Block
from analyze_document_axi.redact.apply import redact_artifacts
from analyze_document_axi.redact.layout import beside_of, label_kind
from analyze_document_axi.redact.resolve import resolve
from analyze_document_axi.redact.rules import RulesDetector, detect_unit
from analyze_document_axi.redact.types import Unit
from analyze_document_axi.redact.units import units_of
from helpers import make_block, make_table_block

LABELS = "Nama / Name\nNomor Rekening / Account Number"


def _form(labels: str, values: str) -> list[Block]:
    """A label block on the left and a value block on the same rows to its right."""
    rows = 14 * (labels.count("\n") + 1)
    return [
        make_block(1, 0, labels, bbox=(72, 100, 212, 100 + rows)),
        make_block(1, 1, values, bbox=(250, 100, 380, 100 + rows)),
    ]


def _redacted_texts(blocks: list[Block]) -> list[str]:
    units = units_of(blocks, [])
    entities = resolve(units, RulesDetector().detect(units))
    new_blocks, _ = redact_artifacts(blocks, [], entities)
    return [block["text"] for block in new_blocks]


# --- the label line --------------------------------------------------------------------------


def test_a_line_that_is_only_a_label_names_a_type() -> None:
    assert label_kind("Nama / Name") == "PERSON"
    assert label_kind("Nomor Rekening / Account Number") == "ACCOUNT"
    assert label_kind("Alamat") == "ADDRESS"
    assert label_kind("Account Holder:") == "PERSON"
    assert label_kind("Tempat/Tgl Lahir") == "BIRTH"


def test_a_line_with_more_than_a_label_is_no_label_line() -> None:
    assert label_kind("Nama: Budi Contoh") is None
    assert label_kind("Dear Sir") is None
    assert label_kind("Nomor Rekening 1234567890") is None
    assert label_kind("Nomor rekening anda akan dikirim") is None
    assert label_kind("") is None


def test_parts_that_name_different_types_are_no_label() -> None:
    assert label_kind("Nomor Rekening / Account Holder") is None


def test_a_money_header_is_no_label() -> None:
    assert label_kind("Saldo") is None
    assert label_kind("Jumlah / Amount") is None


# --- the three scenarios -----------------------------------------------------------------------


def test_two_column_form() -> None:
    blocks = _form(LABELS, "Budi Contoh\n1234567890")
    units = units_of(blocks, [])
    assert units[0].beside == ()
    assert units[1].beside == ("Nama / Name", "Nomor Rekening / Account Number")
    spans = detect_unit(units[1])
    assert [(s.type, units[1].text[s.start : s.end]) for s in spans] == [
        ("PERSON", "Budi Contoh"),
        ("ACCOUNT", "1234567890"),
    ]
    assert _redacted_texts(blocks) == [LABELS, "<PERSON_1>\n<ACCOUNT_1>"]


def test_label_above_its_value() -> None:
    blocks = [make_block(1, 0, "Account Holder\nJane Sample", bbox=(72, 100, 250, 128))]
    units = units_of(blocks, [])
    assert units[0].beside == ("", "Account Holder")
    assert _redacted_texts(blocks) == ["Account Holder\n<PERSON_1>"]


def test_value_of_another_kind_is_kept() -> None:
    for value in ("Januari 2026", "1.250.000,00"):
        blocks = _form("Nomor Rekening", value)
        assert units_of(blocks, [])[1].beside == ("Nomor Rekening",)
        assert detect_unit(units_of(blocks, [])[1]) == []
        assert _redacted_texts(blocks) == ["Nomor Rekening", value]


# --- geometry ----------------------------------------------------------------------------------


def test_a_value_block_with_another_line_count_is_read_by_row() -> None:
    labels = "Nama / Name\nNomor Rekening / Account Number\nAlamat / Address"
    blocks = [
        make_block(1, 0, labels, bbox=(72, 100, 212, 142)),  # rows at 107, 121 and 135
        make_block(1, 1, "1234567890", bbox=(250, 114, 380, 128)),  # one line at 121
    ]
    assert units_of(blocks, [])[1].beside == ("Nomor Rekening / Account Number",)
    assert _redacted_texts(blocks)[1] == "<ACCOUNT_1>"


def test_a_value_block_of_two_lines_next_to_three_labels() -> None:
    labels = "Nama / Name\nNomor Rekening / Account Number\nAlamat / Address"
    blocks = [
        make_block(1, 0, labels, bbox=(72, 100, 212, 142)),
        make_block(1, 1, "Budi Contoh\n1234567890", bbox=(250, 100, 380, 128)),
    ]
    units = units_of(blocks, [])
    assert units[1].beside == ("Nama / Name", "Nomor Rekening / Account Number")
    assert _redacted_texts(blocks)[1] == "<PERSON_1>\n<ACCOUNT_1>"


def test_a_label_with_nothing_beside_it_marks_nothing() -> None:
    alone = [make_block(1, 0, "Nama / Name", bbox=(72, 100, 212, 114))]
    assert units_of(alone, []) == [Unit("block", 0, -1, "Nama / Name")]
    far = [
        make_block(1, 0, "Nama / Name", bbox=(72, 100, 212, 114)),
        make_block(1, 1, "Budi Contoh", bbox=(250, 160, 380, 174)),  # another row
    ]
    assert units_of(far, [])[1].beside == ()
    left = [
        make_block(1, 0, "Nama / Name", bbox=(200, 100, 340, 114)),
        make_block(1, 1, "Budi Contoh", bbox=(72, 100, 190, 114)),  # to its left
    ]
    assert units_of(left, [])[1].beside == ()


def test_a_label_on_another_page_is_no_label() -> None:
    blocks = [
        make_block(1, 0, "Nama / Name", bbox=(72, 100, 212, 114)),
        make_block(2, 0, "Budi Contoh", bbox=(250, 100, 380, 114)),
    ]
    assert units_of(blocks, [])[1].beside == ()


def test_the_nearest_block_to_the_right_is_the_value() -> None:
    blocks = [
        make_block(1, 0, "Nama / Name", bbox=(72, 100, 160, 114)),
        make_block(1, 1, "Budi Contoh", bbox=(180, 100, 260, 114)),
        make_block(1, 2, "Jane Sample", bbox=(300, 100, 380, 114)),
    ]
    assert beside_of(blocks) == {1: ("Nama / Name",)}


def test_a_row_of_labels_has_no_value_beside() -> None:
    blocks = [
        make_block(1, 0, "Nama / Name", bbox=(72, 100, 160, 114)),
        make_block(1, 1, "Nomor Rekening", bbox=(180, 100, 280, 114)),
    ]
    assert beside_of(blocks) == {}


def test_a_label_over_a_label_gives_no_value() -> None:
    blocks = [make_block(1, 0, "Nama / Name\nNomor Rekening", bbox=(72, 100, 212, 128))]
    assert beside_of(blocks) == {}


def test_a_table_is_not_part_of_a_form() -> None:
    table = make_table_block(1, 1, [("Nama", "Nomor Rekening"), ("Budi", "1234567890")])
    assert beside_of([make_block(1, 0, "Nama / Name", bbox=(72, 100, 160, 114)), table]) == {}


def test_a_value_stays_on_its_own_line_when_the_block_has_more_lines() -> None:
    blocks = [make_block(1, 0, "Nama\nBudi Contoh\nTerima kasih", bbox=(72, 100, 250, 142))]
    assert beside_of(blocks) == {0: ("", "Nama", "")}
    assert _redacted_texts(blocks) == ["Nama\n<PERSON_1>\nTerima kasih"]


def test_a_value_found_by_a_form_is_replaced_in_other_texts_too() -> None:
    blocks = [
        *_form("Nama / Name", "Budi Contoh"),
        make_block(1, 2, "Terima kasih, Budi Contoh.", bbox=(72, 300, 300, 312)),
    ]
    assert _redacted_texts(blocks)[1:] == ["<PERSON_1>", "Terima kasih, <PERSON_1>."]


def test_label_stored_after_its_value_on_one_row() -> None:
    # both lines stand on one printed row (12 pt high at 10 pt text), the value first
    row = make_block(1, 0, "Budi Contoh\nNama / Name", bbox=(72, 100, 380, 112))
    assert _redacted_texts([row]) == ["<PERSON_1>\nNama / Name"]


def test_label_under_its_value_on_two_rows_is_not_read_upwards() -> None:
    rows = make_block(1, 0, "Budi Contoh\nNama / Name", bbox=(72, 100, 380, 126))
    assert _redacted_texts([rows]) == ["Budi Contoh\nNama / Name"]
