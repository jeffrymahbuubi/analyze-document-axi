"""Table detection through `index` on synthetic PDFs (add-table-blocks, `specs/pdf-indexing`).

Every test builds an invented document with `make_pdf`, runs `index` and reads the stored blocks.
The detection rule itself is tested apart in `test_tables.py` and `test_tables_guards.py`; this
file checks what a user of `index` sees: summary counts, block kinds and order, boxes, block text,
documents that must stay free of tables, running heads and repeatable ids.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi.contracts import Block
from analyze_document_axi.pdf.blocks import form_blocks
from analyze_document_axi.pdf.reader import read_pdf
from analyze_document_axi.pdf.rows import join_rows
from analyze_document_axi.store import open_job
from helpers import STATEMENT_SIZE, Text, make_pdf, run_cli, statement_pages, table_row

SENTENCE = "This sentence explains the point in plain words and then stops."
STAGE_FILLER = ("Alpha", "Beta", "Gamma", "Delta")


def statement_pdf(path: Path) -> Path:
    """The invented two-page statement of `tests/helpers.py` at its page size."""
    return make_pdf(path, statement_pages(), width=STATEMENT_SIZE[0], height=STATEMENT_SIZE[1])


def index_pdf(pdf: Path, capsys: pytest.CaptureFixture[str], *flags: str) -> dict[str, Any]:
    code, summary = run_cli(["index", str(pdf), *flags], capsys)
    assert code == 0
    return summary


def stored_blocks(summary: dict[str, Any]) -> list[Block]:
    return open_job(str(summary["job"])).blocks()


def _tables(blocks: Sequence[Block]) -> list[Block]:
    return [b for b in blocks if b["kind"] == "table"]


def _page(blocks: Sequence[Block], number: int) -> list[Block]:
    return [b for b in blocks if b["page"] == number]


def _within(box: Sequence[float], expected: Sequence[float], tolerance: float = 2.0) -> bool:
    return all(abs(a - b) <= tolerance for a, b in zip(box, expected, strict=True))


def _reader_box(pdf: Path, page: int, top: float, bottom: float) -> list[float]:
    """Union of the reader's own fragment boxes between two heights: what was really drawn."""
    lines = [
        ln
        for ln in read_pdf(pdf).pages[page - 1].lines
        if top <= ln.bbox[1] and ln.bbox[3] <= bottom
    ]
    assert lines
    return [
        min(ln.bbox[0] for ln in lines),
        min(ln.bbox[1] for ln in lines),
        max(ln.bbox[2] for ln in lines),
        max(ln.bbox[3] for ln in lines),
    ]


# ---- The statement ----------------------------------------------------------------------------


def test_statement_summary_counts_two_tables(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = index_pdf(statement_pdf(tmp_path / "statement.pdf"), capsys)
    assert summary["pages"] == 2
    assert summary["blocks"] == 6
    assert summary["table_blocks"] == 2
    keys = list(summary)
    assert keys.index("table_blocks") == keys.index("code_blocks") + 1


def test_statement_blocks_kinds_order_and_boxes(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = statement_pdf(tmp_path / "statement.pdf")
    blocks = stored_blocks(index_pdf(pdf, capsys))
    one, two = _page(blocks, 1), _page(blocks, 2)
    assert [b["kind"] for b in one] == ["heading", "text", "table"]
    assert [b["kind"] for b in two] == ["heading", "table", "text"]
    assert [b["text"] for b in one[:2]] == [
        "Laporan Portofolio",
        "Nasabah: Budi Contoh\nPeriode: 01-10 Desember 2026",
    ]
    assert two[0]["text"] == "Mutasi Rekening"
    assert two[2]["text"].startswith("Catatan: laporan ini dibuat untuk pengujian")
    assert two[2]["lines"] == 3 and two[2]["table"] is None
    # nothing of a table is left in a block of another kind
    others = "\n".join(b["text"] for b in blocks if b["kind"] != "table")
    for word in ("Reksa Dana Melati", "Total", "01/12/2026", "Tanggal", "Efek"):
        assert word not in others
    # the table boxes equal what the reader drew (the title and the info lines are above them)
    assert _within(one[2]["bbox"], _reader_box(pdf, 1, 115, 300))
    assert _within(two[1]["bbox"], _reader_box(pdf, 2, 75, 175))
    assert all(b["table"] is None for b in blocks if b["kind"] != "table")


def test_statement_block_text_lines_and_tabs(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _tables(stored_blocks(index_pdf(statement_pdf(tmp_path / "s.pdf"), capsys)))
    holdings, transactions = blocks
    assert (holdings["table"] or {})["rows"] == 9 and (holdings["table"] or {})["cols"] == 5
    assert (transactions["table"] or {})["rows"] == 6
    for block, rows in ((holdings, 9), (transactions, 6)):
        lines = block["text"].split("\n")
        assert len(lines) == rows == block["lines"]
        assert all(line.count("\t") == 4 for line in lines)
    total = next(ln for ln in holdings["text"].split("\n") if ln.startswith("Total"))
    assert total.split("\t") == ["Total", "", "52.000.000,00", "52.862.500,00", "862.500,00"]
    assert "Saham Contoh Tbk - (kelas reguler)\t300,00" in holdings["text"]
    assert transactions["text"].split("\n")[3].split("\t")[4] == "2.604.166,67"


def test_index_force_keeps_ids_text_and_cells(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = statement_pdf(tmp_path / "statement.pdf")
    first = index_pdf(pdf, capsys)
    before = stored_blocks(first)
    again = index_pdf(pdf, capsys, "--force")
    assert again["reused"] is False and again["job"] == first["job"]
    after = stored_blocks(again)
    assert after == before  # ids, texts, boxes and every cell, in order
    assert [(b["id"], (b["table"] or {}).get("cells")) for b in after] == [
        (b["id"], (b["table"] or {}).get("cells")) for b in before
    ]


# ---- Scenarios of "Tables are found from text-layer geometry" ---------------------------------


def _grid(top: float, xs: Sequence[float], rows: Sequence[Sequence[str]]) -> list[Text]:
    runs: list[Text] = []
    for i, cells in enumerate(rows):
        runs += table_row(top + 14 * i, xs, cells, size=10)
    return runs


def test_results_table(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = [
        ("Model", "F1", "Acc"),
        ("Baseline", "71,2", "80,5"),
        ("Small", "74,8", "82,1"),
        ("Large", "79,3", "85,9"),
        ("Huge", "81,0", "87,4"),
    ]
    runs = [Text(72, 90, "Results", "hebo", 12), *_grid(120, (72, 200, 280), rows)]
    runs += [Text(72, 220 + 14 * i, SENTENCE) for i in range(3)]
    pdf = make_pdf(tmp_path / "results.pdf", [runs])
    summary = index_pdf(pdf, capsys)
    assert summary["table_blocks"] == 1
    blocks = stored_blocks(summary)
    (block,) = _tables(blocks)
    table = block["table"] or {}
    assert (table["rows"], table["cols"], table["header_rows"]) == (5, 3, 1)
    assert table["columns"] == ["Model", "F1", "Acc"]
    others = "\n".join(b["text"] for b in blocks if b["kind"] != "table")
    assert "Baseline" not in others and "87,4" not in others and "Model" not in others
    assert "Results" in others and SENTENCE in others


def test_key_and_amount(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = [
        ("Biaya sewa", "1.000.000,00"),
        ("Biaya listrik", "350.000,00"),
        ("Biaya air", "75.500,00"),
        ("Biaya internet", "420.000,00"),
    ]
    pdf = make_pdf(tmp_path / "keys.pdf", [_grid(100, (72, 312), rows)])
    summary = index_pdf(pdf, capsys)
    assert summary["table_blocks"] == 1
    (block,) = _tables(stored_blocks(summary))
    table = block["table"] or {}
    assert (table["rows"], table["cols"], table["header_rows"]) == (4, 2, 0)
    assert block["text"].split("\n")[0] == "Biaya sewa\t1.000.000,00"


def test_rows_drawn_as_separate_text_layer_blocks(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [
        ("Model", "R1", "R2", "R3"),
        ("Alpha", "10,5", "11,5", "12,5"),
        ("Beta", "20,5", "21,5", "22,5"),
        ("Gamma", "30,5", "31,5", "32,5"),
        ("Delta", "40,5", "41,5", "42,5"),
    ]
    runs = _grid(100, (72, 170, 250, 330), rows)
    runs = [runs[(7 * i) % len(runs)] for i in range(len(runs))]  # no row order (7 and 20 coprime)
    pdf = make_pdf(tmp_path / "shuffled.pdf", [runs])
    lines = read_pdf(pdf).pages[0].lines
    assert len(lines) == 20
    assert len({ln.group for ln in lines}) > 5  # rows are not text-layer blocks
    summary = index_pdf(pdf, capsys)
    assert summary["table_blocks"] == 1
    (block,) = _tables(stored_blocks(summary))
    assert block["text"].split("\n") == ["\t".join(row) for row in rows]


# ---- Text that must not become a table: indexed, blocks as before this change -----------------


def _blocks_before_this_change(pdf: Path) -> list[tuple[str, list[float]]]:
    """Text and box of the blocks the pipeline formed before tables existed."""
    content = read_pdf(pdf)
    out: list[tuple[str, list[float]]] = []
    for raw in content.pages:
        for block in form_blocks(raw.page, join_rows(raw.lines, raw.width), "0" * 64):
            out.append((block["text"], block["bbox"]))
    return out


def _assert_untouched(pdf: Path, capsys: pytest.CaptureFixture[str]) -> list[Block]:
    summary = index_pdf(pdf, capsys)
    assert summary["table_blocks"] == 0
    blocks = stored_blocks(summary)
    assert not _tables(blocks) and all(b["table"] is None for b in blocks)
    assert [(b["text"], b["bbox"]) for b in blocks] == _blocks_before_this_change(pdf)
    return blocks


def test_paragraph_with_run_in_labels_stays_text(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs: list[Text] = []
    for i in range(8):
        runs += [Text(72, 100 + 14 * i, "Note."), Text(130, 100 + 14 * i, f"{SENTENCE[:40]} {i}")]
    _assert_untouched(make_pdf(tmp_path / "notes.pdf", [runs]), capsys)


def test_numbered_list_stays_text(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs: list[Text] = []
    for i in range(6):
        runs += [Text(72, 100 + 14 * i, f"{i + 1}."), Text(100, 100 + 14 * i, SENTENCE)]
    _assert_untouched(make_pdf(tmp_path / "list.pdf", [runs]), capsys)


def test_code_with_aligned_comments_stays_one_code_block(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs: list[Text] = []
    for i in range(6):
        runs += [
            Text(72, 100 + 12 * i, f"x{i} = compute({i})", "cour", 9),
            Text(250, 100 + 12 * i, "# adds one to the value", "cour", 9),
        ]
    blocks = _assert_untouched(make_pdf(tmp_path / "code.pdf", [runs]), capsys)
    assert [b["kind"] for b in blocks] == ["code"]


def test_two_column_text_stays_text(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs: list[Text] = []
    for i in range(30):
        runs += [
            Text(36, 60 + 10 * i, f"left column text of line {i} in the page {i + 10}", size=8),
            Text(230, 60 + 10 * i, f"right column text of line {i} in the page {i + 10}", size=8),
        ]
    _assert_untouched(make_pdf(tmp_path / "columns.pdf", [runs]), capsys)


def test_words_only_table_stays_text_with_tabs(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    people = [
        ("Alice", "Chair", "Berlin"),
        ("Boris", "Member", "Madrid"),
        ("Chen", "Editor", "Oslo"),
        ("Dana", "Member", "Paris"),
        ("Emil", "Member", "Vienna"),
    ]
    blocks = _assert_untouched(
        make_pdf(tmp_path / "people.pdf", [_grid(100, (72, 170, 270), people)]), capsys
    )
    assert all(b["kind"] == "text" for b in blocks)
    text = "\n".join(b["text"] for b in blocks)
    assert len(text.split("\n")) == 5 and all(ln.count("\t") == 2 for ln in text.split("\n"))


# ---- Running heads ----------------------------------------------------------------------------


def _head(page_number: int) -> list[Text]:
    return [Text(72, 40, str(page_number)), Text(250, 40, "Chapter title")]


def test_running_heads_stay_headers_with_a_table_below_one(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [
        ("Name", "Col A", "Col B", "Col C"),
        *[(f"Row {i}", f"{i},5", f"{i},7", f"{i},9") for i in range(4)],
    ]
    prose = [Text(72, 100 + 14 * i, SENTENCE) for i in range(3)]
    pages = [
        [*_head(1), *prose],
        [*_head(2), *_grid(72, (72, 170, 250, 330), rows)],  # the table starts 20 pt below it
        [*_head(3), *prose],
    ]
    pdf = make_pdf(tmp_path / "heads.pdf", pages)
    summary = index_pdf(pdf, capsys)
    assert summary["table_blocks"] == 1
    assert summary["furniture_blocks"] == 3
    blocks = stored_blocks(summary)
    heads = [b for b in blocks if b["furniture"]]
    assert [(b["page"], b["furniture"]) for b in heads] == [
        (1, "header"),
        (2, "header"),
        (3, "header"),
    ]
    assert all(b["bbox"][3] < 50 for b in heads)
    (block,) = _tables(blocks)
    assert block["page"] == 2 and block["furniture"] is None
    assert block["bbox"][1] > heads[1]["bbox"][3] + 10  # the head row is not part of the table
    assert "Chapter" not in block["text"]
    assert (block["table"] or {})["rows"] == 5
    # a head left on a table page is hidden by `page` as on pages without tables
    code, shown = run_cli(["page", summary["job"], "--page", "2"], capsys)
    assert code == 0 and shown["hidden_furniture"] == 1
    assert [b["kind"] for b in shown["blocks"]] == ["table"]
