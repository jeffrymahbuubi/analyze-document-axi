"""`pack/render.py` (rules R1-R4 of `openspec/changes/add-search-export/design.md`) on hand-built
blocks with invented data."""

from analyze_document_axi.contracts import Block
from analyze_document_axi.pack.render import CITATION, cite, render_block, unit_count
from helpers import make_block, make_table_block

TRANSACTIONS = [
    ["Tanggal", "Keterangan", "Debit", "Kredit", "Saldo"],
    ["01/12/2026", "Setoran tunai", "0,00", "5.000.000,00", "5.000.000,00"],
    ["03/12/2026", "Pembelian Melati", "2.500.000,00", "0,00", "2.500.000,00"],
    ["05/12/2026", "Bunga deposito", "0,00", "104.166,67", "2.604.166,67"],
    ["08/12/2026", "Biaya administrasi", "12.500,00", "0,00", "2.591.666,67"],
    ["10/12/2026", "Penjualan Saham", "0,00", "12.500.000,00", "4.016.666,67"],
]


def code(text: str, whitespace: str = "text-layer") -> Block:
    block = make_block(3, 0, text, kind="code", mono=True)
    block["whitespace"] = "geometry" if whitespace == "geometry" else "text-layer"
    return block


def test_cite_is_one_based_for_cells() -> None:
    block = make_block(14, 2, "x")
    assert cite(block) == f"[p14 {block['id']}]"
    assert cite(block, 0, 0) == f"[p14 {block['id']} r1c1]"
    assert cite(block, 3, 4) == f"[p14 {block['id']} r4c5]"


def test_paragraph() -> None:
    block = make_block(14, 0, "First line of a paragraph\nsecond line")
    assert render_block(block) == f"[p14 {block['id']}]\nFirst line of a paragraph\nsecond line\n\n"


def test_heading_lines_as_stored() -> None:
    block = make_block(2, 0, "3.2 Attention", kind="heading", bold=True)
    assert render_block(block) == f"[p2 {block['id']}]\n3.2 Attention\n\n"


def test_block_ends_with_one_blank_line() -> None:
    blocks = [
        make_block(1, 0, "a\nb"),
        code("x = 1\ny = 2"),
        make_table_block(1, 1, TRANSACTIONS, header_rows=1),
    ]
    for block in blocks:
        text = render_block(block)
        assert text.endswith("\n\n")
        assert not text.endswith("\n\n\n")


def test_code_keeps_indentation_in_a_fence() -> None:
    block = code("def f(x):\n    if x:\n        return 1\n    return 0")
    assert render_block(block) == (
        f"[p3 {block['id']}]\n"
        "```text\ndef f(x):\n    if x:\n        return 1\n    return 0\n```\n\n"
    )


def test_code_with_a_fence_line_gets_a_longer_fence() -> None:
    block = code("a\n```\nb")
    lines = render_block(block).split("\n")
    assert lines[1] == "````text"
    assert lines[-3] == "````"


def test_fence_follows_the_longest_backtick_run() -> None:
    assert render_block(code("x `` y")).split("\n")[1] == "```text"  # never below three
    assert render_block(code("a `````` b\n```")).split("\n")[1] == "```````text"  # six + one


def test_rebuilt_whitespace_note() -> None:
    block = code("if x:\n    y", whitespace="geometry")
    first = render_block(block).split("\n")[0]
    assert first == f"[p3 {block['id']}] whitespace rebuilt, verify before quoting"
    plain = render_block(code("if x:\n    y")).split("\n")[0]
    assert "whitespace" not in plain


def test_whitespace_note_only_on_code() -> None:
    block = make_block(1, 0, "text")
    block["whitespace"] = "geometry"
    assert render_block(block).split("\n")[0] == f"[p1 {block['id']}]"


def test_piece_of_a_text_block() -> None:
    block = make_block(1, 0, "\n".join(f"line {n}" for n in range(1, 901)))
    assert unit_count(block) == 900
    piece = render_block(block, 300, 600)
    lines = piece.split("\n")
    assert lines[0] == f"[p1 {block['id']}] lines 301-600 of 900"
    assert lines[1] == "line 301"
    assert lines[-3] == "line 600"
    assert len(lines) == 1 + 300 + 2


def test_piece_of_code_has_fence_and_notes() -> None:
    block = code("a\nb\nc", whitespace="geometry")
    piece = render_block(block, 0, 2)
    assert piece == (
        f"[p3 {block['id']}] lines 1-2 of 3; whitespace rebuilt, verify before quoting\n"
        "```text\na\nb\n```\n\n"
    )


def test_whole_block_has_no_piece_note() -> None:
    block = make_block(1, 0, "a\nb")
    assert render_block(block, 0, 2) == render_block(block)
    assert render_block(block, 0, 99) == render_block(block)


def test_citation_pattern_matches_every_citation_line() -> None:
    blocks = [
        make_block(14, 0, "a\nb"),
        code("x"),
        make_table_block(2, 1, TRANSACTIONS, header_rows=1),
    ]
    for block in blocks:
        first = render_block(block).split("\n")[0]
        found = CITATION.match(first)
        assert found is not None
        assert found.group(1) == str(block["page"])
        assert found.group(2) == block["id"]
    cell = CITATION.fullmatch(cite(blocks[2], 3, 4))
    assert cell is not None
    assert cell.groups() == ("2", blocks[2]["id"], "4", "5")


def test_citation_pattern_skips_the_part_header_form() -> None:
    header = (
        "Cite a block as [p<page> <block id>] and a table cell as "
        "[p<page> <block id> r<row>c<col>]."
    )
    assert CITATION.search(header) is None


def test_transactions_table() -> None:
    block = make_table_block(2, 0, TRANSACTIONS, header_rows=1)
    lines = render_block(block).split("\n")
    assert lines[0] == f"[p2 {block['id']}] table 6x5, 1 header row"
    assert lines[1] == "| row | c1: Tanggal | c2: Keterangan | c3: Debit | c4: Kredit | c5: Saldo |"
    assert lines[2] == "|---|---|---|---|---|---|"
    rows = lines[3:-2]
    assert [r.split(" | ")[0] for r in rows] == [f"| r{n}" for n in range(2, 7)]
    assert rows[0] == "| r2 | 01/12/2026 | Setoran tunai | 0,00 | 5.000.000,00 | 5.000.000,00 |"
    assert lines[-2:] == ["", ""]


def test_amount_stays_text() -> None:
    block = make_table_block(2, 0, TRANSACTIONS, header_rows=1)
    assert "| 12.500.000,00 |" in render_block(block)


def test_two_header_rows_and_no_repeat_of_them() -> None:
    rows = [
        ["Efek", "Jumlah", "Nilai"],
        ["Security", "Units", "Value"],
        ["Reksa Dana Melati", "1.250,00", "12.500.000,00"],
    ]
    block = make_table_block(1, 0, rows, header_rows=2)
    lines = render_block(block).split("\n")
    assert lines[0].endswith("table 3x3, 2 header rows")
    assert lines[1] == "| row | c1: Efek Security | c2: Jumlah Units | c3: Nilai Value |"
    assert lines[3:-2] == ["| r3 | Reksa Dana Melati | 1.250,00 | 12.500.000,00 |"]


def test_column_without_a_name_is_c_and_its_number() -> None:
    rows = [["Tanggal", "", "Saldo"], ["01/12/2026", "Setoran", "5,00"]]
    block = make_table_block(1, 0, rows, header_rows=1)
    assert render_block(block).split("\n")[1] == "| row | c1: Tanggal | c2 | c3: Saldo |"


def test_empty_cell_is_an_empty_markdown_cell() -> None:
    rows = [["A", "B", "C"], ["x", "", "z"]]
    block = make_table_block(1, 0, rows, header_rows=1)
    assert render_block(block).split("\n")[3] == "| r2 | x |  | z |"


def test_pipe_in_a_cell_is_escaped() -> None:
    rows = [["A", "B"], ["x | y", "z"]]
    block = make_table_block(1, 0, rows, header_rows=1)
    assert render_block(block).split("\n")[3] == "| r2 | x \\| y | z |"


def test_table_without_header_rows() -> None:
    block = make_table_block(1, 0, [["1", "2"], ["3", "4"]], header_rows=0)
    lines = render_block(block).split("\n")
    assert lines[0].endswith("table 2x2, 0 header rows")
    assert lines[1] == "| row | c1 | c2 |"
    assert lines[3:5] == ["| r1 | 1 | 2 |", "| r2 | 3 | 4 |"]


def _long_table() -> Block:
    rows = [["Nomor", "Nilai"], *([f"n{n}", f"{n},00"] for n in range(1, 400))]
    return make_table_block(1, 0, rows, header_rows=1)


def test_piece_of_a_table_repeats_the_header_line() -> None:
    block = _long_table()
    assert unit_count(block) == 400
    lines = render_block(block, 1, 200).split("\n")
    assert lines[0] == f"[p1 {block['id']}] table 400x2, 1 header row; rows 2-200 of 400"
    assert lines[1] == "| row | c1: Nomor | c2: Nilai |"
    assert lines[3] == "| r2 | n1 | 1,00 |"
    assert lines[-3] == "| r200 | n199 | 199,00 |"


def test_piece_after_the_header_rows() -> None:
    block = _long_table()
    lines = render_block(block, 300, 400).split("\n")
    assert lines[0].endswith("rows 301-400 of 400")
    assert lines[1] == "| row | c1: Nomor | c2: Nilai |"
    assert lines[3] == "| r301 | n300 | 300,00 |"
    assert lines[-3] == "| r400 | n399 | 399,00 |"


def test_piece_inside_the_header_rows_prints_no_row_for_them() -> None:
    rows = [["A", "B"], ["C", "D"], ["1", "2"], ["3", "4"]]
    block = make_table_block(1, 0, rows, header_rows=2)
    lines = render_block(block, 0, 3).split("\n")
    assert lines[0].endswith("2 header rows; rows 1-3 of 4")
    assert lines[3:-2] == ["| r3 | 1 | 2 |"]
