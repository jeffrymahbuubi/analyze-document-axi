"""Rows of a page that the reader left as text lines (rules R2 to R4 of the layout rules).

A table without a table block (one block per row, cells joined by a tab), a row of headings that
is no field, and a stack of field rows whose label is joined to its value by one space. Blocks
are built by hand as in `test_redact_layout_below`; every name and number is invented.
"""

import pytest

from analyze_document_axi.contracts import Block
from analyze_document_axi.redact.text_rows import stack_span, stacked_lines, table_rows
from helpers import make_block
from test_redact_layout_below import TAB, found, redacted, stack

HEADINGS = f"Nama Peserta{TAB}Paket{TAB}Harga"
COURSE_ROWS = (
    f"Anisa Contoh{TAB}Kelas Dasar{TAB}Rp 1.200.000",
    f"Bagas Teladan{TAB}Kelas Dasar{TAB}Rp 1.200.000",
    f"Citra Misal{TAB}Kelas Lanjut{TAB}Rp 1.800.000",
)
RECORD = (
    f"Name Jane Sample{TAB}Staff no. KC-2271",
    f"DOB{TAB}03/11/1985",
    "Address 52 Sample Street, Exampleton 0110",
)


def without_boxes(blocks: list[Block]) -> list[Block]:
    for block in blocks:
        block["bbox"] = []
    return blocks


# --- rows of cells under a row of headings ----------------------------------------------------


def test_a_name_column_in_rows_of_text() -> None:
    blocks = stack(HEADINGS, *COURSE_ROWS)
    assert found(blocks) == [
        ("PERSON", "Anisa Contoh"),
        ("PERSON", "Bagas Teladan"),
        ("PERSON", "Citra Misal"),
    ]
    assert redacted(blocks) == [
        HEADINGS,
        f"<PERSON_1>{TAB}Kelas Dasar{TAB}Rp 1.200.000",
        f"<PERSON_2>{TAB}Kelas Dasar{TAB}Rp 1.200.000",
        f"<PERSON_3>{TAB}Kelas Lanjut{TAB}Rp 1.800.000",
    ]


def test_every_row_gets_the_headings_and_the_heading_row_gets_none() -> None:
    assert table_rows(stack(HEADINGS, *COURSE_ROWS)) == {
        0: ("", "", ""),
        1: ("Nama Peserta", "Paket", "Harga"),
        2: ("Nama Peserta", "Paket", "Harga"),
        3: ("Nama Peserta", "Paket", "Harga"),
    }


def test_a_found_cell_is_replaced_in_the_text_of_its_row_and_elsewhere() -> None:
    blocks = [*stack(HEADINGS, *COURSE_ROWS, "Terima kasih, Anisa Contoh.")]
    assert redacted(blocks)[1:] == [
        f"<PERSON_1>{TAB}Kelas Dasar{TAB}Rp 1.200.000",
        f"<PERSON_2>{TAB}Kelas Dasar{TAB}Rp 1.200.000",
        f"<PERSON_3>{TAB}Kelas Lanjut{TAB}Rp 1.800.000",
        "Terima kasih, <PERSON_1>.",
    ]


def test_a_column_under_a_place_heading_is_kept() -> None:
    blocks = stack(f"Nama{TAB}Kota", f"Budi Contoh{TAB}Kuala Lumpur", f"Rina Teladan{TAB}New York")
    assert found(blocks) == [("PERSON", "Budi Contoh"), ("PERSON", "Rina Teladan")]
    assert redacted(blocks) == [
        f"Nama{TAB}Kota",
        f"<PERSON_1>{TAB}Kuala Lumpur",
        f"<PERSON_2>{TAB}New York",
    ]


def test_an_unknown_heading_above_amounts_is_a_table() -> None:
    blocks = stack(
        f"Name{TAB}Acct No{TAB}Gaji",
        f"Jane Sample{TAB}60418833{TAB}8.500.000",
        f"John Example{TAB}60418844{TAB}7.250.000",
    )
    assert found(blocks) == [
        ("PERSON", "Jane Sample"),
        ("ACCOUNT", "60418833"),
        ("PERSON", "John Example"),
        ("ACCOUNT", "60418844"),
    ]
    assert redacted(blocks)[1:] == [
        f"<PERSON_1>{TAB}<ACCOUNT_1>{TAB}8.500.000",
        f"<PERSON_2>{TAB}<ACCOUNT_2>{TAB}7.250.000",
    ]


# --- what is no table of text rows --------------------------------------------------------------


def test_a_form_of_two_columns_is_no_table() -> None:
    blocks = stack(f"Nama{TAB}Budi Contoh", f"Alamat{TAB}Jl. Melati 5", f"Telp{TAB}0812-3456-7890")
    assert table_rows(blocks) == {}
    assert found(blocks) == [
        ("PERSON", "Budi Contoh"),
        ("ADDRESS", "Jl. Melati 5"),
        ("PHONE", "0812-3456-7890"),
    ]
    assert redacted(blocks) == [
        f"Nama{TAB}<PERSON_1>",
        f"Alamat{TAB}<ADDRESS_1>",
        f"Telp{TAB}<PHONE_1>",
    ]


def test_a_product_column_is_no_name_column() -> None:
    lines = (
        f"Nama Barang{TAB}Qty{TAB}Harga",
        f"Kelas Dasar{TAB}1{TAB}Rp 1.200.000",
        f"Kelas Lanjut{TAB}2{TAB}Rp 1.800.000",
    )
    assert found(stack(*lines)) == []
    assert redacted(stack(*lines)) == list(lines)


def test_a_column_of_labels_below_a_name_heading_is_a_form() -> None:
    blocks = stack(f"Nama{TAB}Alamat", f"Nama{TAB}Budi Contoh", f"Nama{TAB}Rina Teladan")
    assert table_rows(blocks) == {}


def test_a_row_of_headings_alone_has_no_rows() -> None:
    assert table_rows(stack(HEADINGS)) == {}
    assert found(stack(HEADINGS)) == []


def test_one_row_under_the_headings_is_no_table() -> None:
    blocks = stack(HEADINGS, COURSE_ROWS[0])
    assert table_rows(blocks) == {}
    assert found(blocks) == []
    assert found(stack(HEADINGS, *COURSE_ROWS[:2])) == [
        ("PERSON", "Anisa Contoh"),
        ("PERSON", "Bagas Teladan"),
    ]


def test_rows_more_than_one_and_a_half_font_sizes_apart_are_no_table() -> None:
    assert found(stack(HEADINGS, *COURSE_ROWS, gap_em=2.0)) == []
    assert found(stack(HEADINGS, *COURSE_ROWS, gap_em=1.4)) != []


def test_a_row_with_another_number_of_cells_ends_the_table() -> None:
    blocks = stack(HEADINGS, COURSE_ROWS[0], f"Bagas Teladan{TAB}Kelas Dasar", COURSE_ROWS[2])
    assert table_rows(blocks) == {}


def test_a_row_at_another_left_edge_ends_the_table() -> None:
    blocks = stack(HEADINGS, COURSE_ROWS[0])
    blocks.append(make_block(1, 2, COURSE_ROWS[1], bbox=(100, 160, 340, 173)))
    assert table_rows(blocks) == {}


def test_an_unknown_heading_above_words_is_no_table() -> None:
    blocks = stack(
        f"Nama{TAB}Zorplex",
        f"Budi Contoh{TAB}Brightleaf Grocers",
        f"Rina Teladan{TAB}Supermarket Segar Jaya",
    )
    assert table_rows(blocks) == {}
    assert [text for _, text in found(blocks)] == [
        "Zorplex"
    ]  # the unknown heading after a name label, as before


# --- a row of headings is no field --------------------------------------------------------------


def test_headings_in_one_row_are_kept() -> None:
    assert found(stack(HEADINGS)) == []
    assert redacted(stack(HEADINGS)) == [HEADINGS]


def test_a_value_after_a_label_and_a_gap_is_still_replaced() -> None:
    blocks = stack(f"Nama Lengkap{TAB}Siti Rahmawati")
    assert found(blocks) == [("PERSON", "Siti Rahmawati")]
    assert redacted(blocks) == [f"Nama Lengkap{TAB}<PERSON_1>"]


# --- a label joined to its value by one space in a stack of field rows ---------------------------


def test_an_employee_record_without_colons() -> None:
    blocks = stack(*RECORD)
    assert found(blocks) == [
        ("PERSON", "Jane Sample"),
        ("ID", "KC-2271"),
        ("BIRTH", "03/11/1985"),
        ("ADDRESS", "52 Sample Street, Exampleton 0110"),
    ]
    assert redacted(blocks) == [
        f"Name <PERSON_1>{TAB}Staff no. <ID_1>",
        f"DOB{TAB}<BIRTH_1>",
        "Address <ADDRESS_1>",
    ]


def test_the_lines_of_a_stack_may_be_in_one_block() -> None:
    block = make_block(1, 0, "\n".join(RECORD), bbox=(72, 100, 312, 139))
    assert found([block]) == [
        ("PERSON", "Jane Sample"),
        ("ID", "KC-2271"),
        ("BIRTH", "03/11/1985"),
        ("ADDRESS", "52 Sample Street, Exampleton 0110"),
    ]


def test_a_stack_needs_blocks_that_are_close() -> None:
    assert found(stack(*RECORD, gap_em=1.4)) == [("ID", "KC-2271"), ("BIRTH", "03/11/1985")]


def test_no_field_row_near_means_the_line_is_kept() -> None:
    blocks = stack("Name Jane Sample", "Some other text here")
    assert stacked_lines(blocks) == {}
    assert found(blocks) == []
    assert redacted(blocks) == ["Name Jane Sample", "Some other text here"]


def test_the_lines_next_to_a_field_row_are_flagged() -> None:
    assert stacked_lines(stack(*RECORD)) == {0: (True,), 2: (True,)}


# --- the value after a label joined by one space --------------------------------------------------


def test_a_line_of_a_table_of_contents_is_no_field() -> None:
    blocks = stack(f"Name Mangling Rules{TAB}45", f"Address Space Layout{TAB}12", f"Email{TAB}30")
    assert ("PERSON", "Mangling Rules") not in found(blocks)
    assert redacted(blocks)[0] == f"Name Mangling Rules{TAB}45"


def test_a_sentence_after_the_label_is_kept() -> None:
    blocks = stack(
        "Name of the applicant as on the passport",
        f"DOB{TAB}03/11/1985",
        "Address verification takes 2 days",
    )
    assert found(blocks) == [("BIRTH", "03/11/1985")]
    assert redacted(blocks)[0] == "Name of the applicant as on the passport"
    assert redacted(blocks)[2] == "Address verification takes 2 days"


@pytest.mark.parametrize(
    ("line", "value"),
    [
        ("Name Jane Sample", "Jane Sample"),
        (f"Name Jane Sample{TAB}Staff no. KC-2271", "Jane Sample"),
        ("Nama Lengkap Siti Rahmawati", "Siti Rahmawati"),
        ("Address 52 Sample Street, Exampleton 0110", "52 Sample Street, Exampleton 0110"),
    ],
)
def test_the_value_after_a_name_or_address_label(line: str, value: str) -> None:
    span = stack_span(line)
    assert span is not None and line[span.start : span.end] == value


@pytest.mark.parametrize(
    "line",
    [
        f"Name Jane Sample{TAB}something else",  # a cell after the value that is no label
        "Name Jane Sample Ltd",  # an organisation word
        "Address Space Layout",  # no house number
        "Alamat Jl. Melati 5",  # no capitalised word after the house number
        " Name Jane Sample",  # a line that starts with a space
        "Name Jane",  # a single word is no name
        "Email Jane Sample",  # not a name or address label
    ],
)
def test_no_value_after_a_label_that_does_not_fit(line: str) -> None:
    assert stack_span(line) is None


# --- a block without a box ------------------------------------------------------------------------


def test_a_block_without_a_box_gets_none_of_the_new_marks() -> None:
    rows = without_boxes(stack(HEADINGS, *COURSE_ROWS))
    assert table_rows(rows) == {}
    assert found(rows) == []
    record = without_boxes(stack(*RECORD))
    assert stacked_lines(record) == {}
    assert found(record) == [("ID", "KC-2271"), ("BIRTH", "03/11/1985")]
    assert redacted(record) == [
        f"Name Jane Sample{TAB}Staff no. <ID_1>",
        f"DOB{TAB}<BIRTH_1>",
        "Address 52 Sample Street, Exampleton 0110",
    ]
