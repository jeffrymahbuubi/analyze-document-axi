"""The units a detector reads (add-redaction, U3): blocks, table cells and section titles."""

from analyze_document_axi.contracts import Section
from analyze_document_axi.redact.types import Unit
from analyze_document_axi.redact.units import units_of
from helpers import make_block, make_figure_block, make_table_block


def make_section(title: str) -> Section:
    return {
        "id": "s1",
        "level": 1,
        "title": title,
        "parent": None,
        "page": 1,
        "label": None,
        "source": "bookmark",
        "anchor": "matched",
        "start": 0,
        "end": 1,
    }


def test_one_unit_per_block_with_text() -> None:
    blocks = [make_block(1, 0, "Nasabah: Jane Sample"), make_block(1, 1, "Alamat: Jl. Contoh 5")]
    assert units_of(blocks, []) == [
        Unit("block", 0, -1, "Nasabah: Jane Sample"),
        Unit("block", 1, -1, "Alamat: Jl. Contoh 5"),
    ]


def test_a_block_without_text_and_a_figure_give_no_unit() -> None:
    blocks = [
        make_block(1, 0, ""),
        make_figure_block(1, 1, bbox=(72, 200, 300, 300), name="Figure 1"),
        make_block(1, 2, "After the figure"),
    ]
    assert units_of(blocks, []) == [Unit("block", 2, -1, "After the figure")]


def test_a_table_gives_one_unit_per_cell_with_the_column_name_as_context() -> None:
    table = make_table_block(
        1,
        1,
        [("Tanggal", "Keterangan"), ("01/12", "TRANSFER KE JANE SAMPLE"), ("02/12", "")],
        header_rows=1,
    )
    blocks = [make_block(1, 0, "Mutasi"), table]
    units = units_of(blocks, [])
    assert units == [
        Unit("block", 0, -1, "Mutasi"),
        Unit("cell", 1, 0, "Tanggal", ""),
        Unit("cell", 1, 1, "Keterangan", ""),
        Unit("cell", 1, 2, "01/12", "Tanggal"),
        Unit("cell", 1, 3, "TRANSFER KE JANE SAMPLE", "Keterangan"),
        Unit("cell", 1, 4, "02/12", "Tanggal"),
    ]
    cells = table["table"]["cells"] if table["table"] else []
    assert all(units[number + 1].text == cell["text"] for number, cell in enumerate(cells))


def test_a_table_without_header_rows_has_no_context() -> None:
    table = make_table_block(1, 0, [("a1", "b1"), ("a2", "b2")])
    assert [u.context for u in units_of([table], [])] == ["", "", "", ""]


def test_section_titles_come_last_in_their_order() -> None:
    blocks = [make_block(1, 0, "Text")]
    sections = [make_section("Bab 1 Pendahuluan"), make_section("Bab 2")]
    units = units_of(blocks, sections)
    assert units[1:] == [
        Unit("section", 0, -1, "Bab 1 Pendahuluan"),
        Unit("section", 1, -1, "Bab 2"),
    ]


def test_nothing_gives_no_units() -> None:
    assert units_of([], []) == []


def test_a_block_has_the_label_beside_or_above_each_of_its_lines() -> None:
    blocks = [
        make_block(1, 0, "Nama / Name\nNomor Rekening", bbox=(72, 100, 212, 128)),
        make_block(1, 1, "Budi Contoh\n1234567890", bbox=(250, 100, 380, 128)),
        make_block(1, 2, "Nasabah: Jane Sample", bbox=(72, 300, 300, 312)),
    ]
    units = units_of(blocks, [])
    assert [u.beside for u in units] == [
        (),
        ("Nama / Name", "Nomor Rekening"),
        (),
    ]
    assert units[1] == Unit(
        "block", 1, -1, "Budi Contoh\n1234567890", "", ("Nama / Name", "Nomor Rekening")
    )
