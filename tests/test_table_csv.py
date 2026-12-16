"""`table_csv`: the grid of a stored table as CSV bytes and the formula guard. Invented tables."""

import csv
import io
from collections.abc import Sequence

import pytest

from analyze_document_axi.contracts import Table, TableCell
from analyze_document_axi.table_csv import csv_bytes, is_formula_like, table_grid
from helpers import STATEMENT_TRANSACTIONS, make_table_block

HEAD = ("Tanggal", "Keterangan", "Debit", "Kredit", "Saldo")


def records(data: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(data.decode("utf-8"), newline="")))


def table_of(
    rows: Sequence[Sequence[str]], header_rows: int = 0
) -> Table:  # a regular grid, no spans
    table = make_table_block(1, 0, rows, header_rows=header_rows)["table"]
    assert table is not None
    return table


def cell(row: int, col: int, text: str, span: int = 1) -> TableCell:
    return {"row": row, "col": col, "span": span, "bbox": [0.0, 0.0, 1.0, 1.0], "text": text}


def free_table(rows: int, cols: int, cells: list[TableCell], header_rows: int = 0) -> Table:
    return {
        "rows": rows,
        "cols": cols,
        "header_rows": header_rows,
        "columns": [""] * cols,
        "col_x": [[0.0, 1.0]] * cols,
        "cells": cells,
        "source": "geometry",
    }


# --- records and fields --------------------------------------------------------------------------


def test_six_by_five_table_gives_six_records_of_five_fields() -> None:
    rows = [HEAD, *STATEMENT_TRANSACTIONS]
    data, guarded = csv_bytes(table_of(rows, header_rows=1))
    assert guarded == 0
    parsed = records(data)
    assert len(parsed) == 6 and all(len(r) == 5 for r in parsed)
    assert parsed == [list(r) for r in rows]
    assert parsed[0] == list(HEAD)  # the header row stays the first record


def test_record_n_field_m_is_cell_rn_cm() -> None:
    table = table_of([HEAD, *STATEMENT_TRANSACTIONS], header_rows=1)
    parsed = records(csv_bytes(table)[0])
    for c in table["cells"]:
        assert parsed[c["row"]][c["col"]] == c["text"]
    assert parsed[3][4] == "2.604.166,67"  # r4c5


def test_two_header_rows_stay_two_records() -> None:
    rows = [
        ("Efek", "Nilai", ""),
        ("Security", "Value", "Gain"),
        ("Alpha", "1,00", "2,00"),
    ]
    parsed = records(csv_bytes(table_of(rows, header_rows=2))[0])
    assert parsed[:2] == [list(rows[0]), list(rows[1])]
    assert len(parsed) == 3


def test_no_header_rows() -> None:
    rows = [("a", "b"), ("c", "d")]
    assert records(csv_bytes(table_of(rows, header_rows=0))[0]) == [["a", "b"], ["c", "d"]]


def test_missing_cell_gives_an_empty_field() -> None:
    table = free_table(2, 3, [cell(0, 0, "a"), cell(0, 1, "b"), cell(0, 2, "c"), cell(1, 0, "d")])
    assert records(csv_bytes(table)[0]) == [["a", "b", "c"], ["d", "", ""]]
    assert table_grid(table)[1] == ["d", "", ""]


def test_spanning_cell_stands_in_its_first_column() -> None:
    table = free_table(
        2,
        4,
        [cell(0, 0, "Item"), cell(0, 1, "Quarter", span=3), cell(1, 0, "x")]
        + [cell(1, c, str(c)) for c in (1, 2, 3)],
    )
    assert records(csv_bytes(table)[0]) == [["Item", "Quarter", "", ""], ["x", "1", "2", "3"]]


def test_two_cells_in_one_slot_are_joined_by_one_space() -> None:
    table = free_table(1, 2, [cell(0, 0, "ab"), cell(0, 0, "cd"), cell(0, 1, "e")])
    assert table_grid(table) == [["ab cd", "e"]]


@pytest.mark.parametrize("row,col", [(2, 0), (0, 2), (-1, 0), (0, -1)])
def test_cell_outside_the_grid_raises(row: int, col: int) -> None:
    table = free_table(2, 2, [cell(row, col, "x")])
    with pytest.raises(ValueError, match="outside the 2x2 grid"):
        csv_bytes(table)


def test_empty_table_gives_no_bytes() -> None:
    assert csv_bytes(free_table(0, 0, [])) == (b"", 0)


# --- format --------------------------------------------------------------------------------------


def test_comma_quote_and_non_ascii_round_trip() -> None:
    texts = ['Smith, "Bo"', "Größe", "日本語", "plain"]
    table = free_table(1, 4, [cell(0, i, t) for i, t in enumerate(texts)])
    data, _ = csv_bytes(table)
    assert records(data) == [texts]
    assert b'"Smith, ""Bo"""' in data
    assert "Größe".encode() in data


def test_no_bom_and_crlf_after_every_record() -> None:
    data, _ = csv_bytes(table_of([("a", "b"), ("c", "d"), ("e", "f")]))
    assert not data.startswith(b"\xef\xbb\xbf")
    assert data == b"a,b\r\nc,d\r\ne,f\r\n"


def test_same_bytes_on_a_second_call() -> None:
    table = table_of([HEAD, *STATEMENT_TRANSACTIONS], header_rows=1)
    assert csv_bytes(table) == csv_bytes(table)


# --- formula guard -------------------------------------------------------------------------------

# Full-width `=`, `+`, `-` and `@` (U+FF1D, U+FF0B, U+FF0D, U+FF20).
FULL_WIDTH = [chr(0xFF1D), chr(0xFF0B), chr(0xFF0D), chr(0xFF20)]
GUARDED = [
    "=1+1",
    '=HYPERLINK("http://example.test","x")',
    "@handle",
    "+text",
    "-text",
    "-SUM(A1:A9)",
    "\tindented",
    f"{FULL_WIDTH[0]}1+1",
    f"{FULL_WIDTH[1]}x",
    f"{FULL_WIDTH[2]}x",
    f"{FULL_WIDTH[3]}x",
    "+1+cmd",
    "-1,5 x",
]
PLAIN = [
    "-1.250,00",
    "-",
    "--",
    "+62 812-0000-0000",
    "+5%",
    "<PERSON_1>",
    "12.500.000,00",
    "",
    "text",
    "a=b",
]


@pytest.mark.parametrize("text", GUARDED)
def test_guarded_cells_get_an_apostrophe(text: str) -> None:
    assert is_formula_like(text)
    table = free_table(1, 1, [cell(0, 0, text)])
    data, guarded = csv_bytes(table)
    assert guarded == 1
    assert records(data) == [["'" + text]]


@pytest.mark.parametrize("text", PLAIN)
def test_plain_cells_are_written_as_stored(text: str) -> None:
    assert not is_formula_like(text)
    data, guarded = csv_bytes(free_table(1, 1, [cell(0, 0, text)]))
    assert guarded == 0
    assert records(data) == [[text]]


def test_guard_counts_every_guarded_cell() -> None:
    table = free_table(
        2, 2, [cell(0, 0, "=A1"), cell(0, 1, "ok"), cell(1, 0, "@b"), cell(1, 1, "-")]
    )
    data, guarded = csv_bytes(table)
    assert guarded == 2
    assert records(data) == [["'=A1", "ok"], ["'@b", "-"]]


def test_without_the_guard_every_cell_stays_and_the_count_is_zero() -> None:
    table = free_table(1, 3, [cell(0, 0, "=1+1"), cell(0, 1, "@x"), cell(0, 2, "-SUM(A1)")])
    data, guarded = csv_bytes(table, guard=False)
    assert guarded == 0
    assert records(data) == [["=1+1", "@x", "-SUM(A1)"]]


def test_a_joined_slot_is_guarded_on_its_joined_text() -> None:
    table = free_table(1, 1, [cell(0, 0, "=A"), cell(0, 0, "b")])
    assert records(csv_bytes(table)[0]) == [["'=A b"]]
