"""The statement through the lookups: index, page, section, table, cursors, no PDF afterwards.

Invented documents only (`statement_pages()` and a generated 40-row statement). Every command runs
in process through `cli.run`; the raw stdout is kept so budgets and repeated outputs are exact.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block
from analyze_document_axi.store import open_job
from helpers import (
    STATEMENT_SIZE,
    STATEMENT_TRANSACTION_X,
    Text,
    make_pdf,
    table_row,
)
from test_table_layouts import index_pdf, statement_pdf

BUDGET = 500
ROWS = 40  # one header row and 39 data rows
HOLDING_FIELDS = [
    "Efek Security",
    "Jumlah Unit Units",
    "Nilai Beli Cost",
    "Nilai Pasar Market Value",
    "Laba/Rugi Gain/Loss",
]
TRANSACTION_FIELDS = ["Tanggal", "Keterangan", "Debit", "Kredit", "Saldo"]


def call(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, dict[str, Any]]:
    """Run the CLI; returns the exit code, the raw stdout and stdout decoded as TOON."""
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip())


def _table_block(job: str, page: int) -> Block:
    (block,) = [b for b in open_job(job).blocks() if b["kind"] == "table" and b["page"] == page]
    return block


def _inside(box: list[float], outer: list[float], slack: float = 0.5) -> bool:
    return (
        box[0] >= outer[0] - slack
        and box[1] >= outer[1] - slack
        and box[2] <= outer[2] + slack
        and box[3] <= outer[3] + slack
    )


# ---- Statement lookups ------------------------------------------------------------------------


def test_page_shows_pointer_row_and_tables_entry(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(index_pdf(statement_pdf(tmp_path / "statement.pdf"), capsys)["job"])
    code, _, page = call(["page", job, "--page", "1"], capsys)
    assert code == 0 and page["truncated"] is False
    kinds = [b["kind"] for b in page["blocks"]]
    assert kinds == ["heading", "text", "table"]
    pointer = page["blocks"][2]
    block = _table_block(job, 1)
    assert pointer["id"] == block["id"] and pointer["text"] == "table 9x5, see tables"
    assert [float(v) for v in str(pointer["bbox"]).split(",")] == pytest.approx(block["bbox"])
    keys = list(page)
    assert keys.index("tables") == keys.index("blocks") + 1

    (entry,) = page["tables"]
    assert entry["id"] == block["id"]
    assert (entry["size"], entry["header_rows"], entry["rows_shown"]) == ("9x5", 2, "1-9 of 9")
    rows = entry["rows"]
    assert len(rows) == 7
    assert all(list(row) == HOLDING_FIELDS for row in rows)
    first = rows[1]
    assert first["Efek Security"] == "Reksa Dana Melati"
    assert first["Nilai Beli Cost"] == "12.500.000,00"
    assert isinstance(first["Nilai Beli Cost"], str)  # an amount stays text
    assert rows[-1]["Efek Security"] == "Total" and rows[-1]["Jumlah Unit Units"] == ""
    assert rows[4]["Efek Security"] == "Saham Contoh Tbk - (kelas reguler)"
    assert any("table" in line and block["id"] in line for line in page["help"])


def test_page_without_a_table_has_no_tables_field(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = make_pdf(
        tmp_path / "plain.pdf", [[Text(72, 100 + 14 * i, "Plain prose.") for i in range(3)]]
    )
    job = str(index_pdf(pdf, capsys)["job"])
    _, _, page = call(["page", job, "--page", "1"], capsys)
    assert "tables" not in page


def test_section_shows_the_same_table(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(index_pdf(statement_pdf(tmp_path / "statement.pdf"), capsys)["job"])
    _, _, page = call(["page", job, "--page", "1"], capsys)
    code, _, toc = call(["toc", job], capsys)
    assert code == 0
    first = toc["sections"][0]["id"]
    code, _, section = call(["section", job, str(first)], capsys)
    assert code == 0 and section["truncated"] is False
    table_rows = [b for b in section["blocks"] if b["kind"] == "table"]
    assert [b["text"] for b in table_rows] == ["table 9x5, see tables"]
    assert section["tables"][0] == page["tables"][0]
    assert any("for a box per cell" in line for line in section["help"])


def test_table_lists_both_tables(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(index_pdf(statement_pdf(tmp_path / "statement.pdf"), capsys)["job"])
    code, _, listing = call(["table", job], capsys)
    assert code == 0
    assert listing["count"] == "2 of 2 total"
    first, second = listing["tables"]
    assert (first["page"], first["rows"], first["cols"]) == (1, 9, 5)
    assert (second["page"], second["rows"], second["cols"]) == (2, 6, 5)
    assert first["id"] == _table_block(job, 1)["id"]
    assert str(second["columns"]) == " | ".join(TRANSACTION_FIELDS)
    assert str(first["columns"]).startswith("Efek Security | Jumlah Unit Units")
    assert any(f"table {job} {first['id']}" in line for line in listing["help"])


def test_table_lookup_gives_a_box_per_cell(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(index_pdf(statement_pdf(tmp_path / "statement.pdf"), capsys)["job"])
    block = _table_block(job, 2)
    code, _, doc = call(["table", job, block["id"]], capsys)
    assert code == 0
    assert doc["table"] == block["id"] and doc["page"] == 2
    assert (doc["size"], doc["header_rows"]) == ("6x5", 1)
    assert doc["count"] == "6 of 6 total" and doc["truncated"] is False
    assert "next" not in doc
    assert [float(v) for v in str(doc["bbox"]).split(",")] == pytest.approx(block["bbox"])
    assert list(doc["columns"]) == TRANSACTION_FIELDS
    cells = doc["cells"]
    assert len(cells) == 30
    assert [(c["row"], c["col"]) for c in cells] == [
        (r, c) for r in range(1, 7) for c in range(1, 6)
    ]
    cell = next(c for c in cells if (c["row"], c["col"]) == (4, 5))
    assert cell["text"] == "2.604.166,67" and cell["span"] == 1
    box = [float(v) for v in str(cell["bbox"]).split(",")]
    assert _inside(box, block["bbox"]) and box[2] > box[0] and box[3] > box[1]
    assert all(_inside([float(v) for v in str(c["bbox"]).split(",")], block["bbox"]) for c in cells)


def test_lookups_are_the_same_after_the_pdf_is_deleted(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = statement_pdf(tmp_path / "statement.pdf")
    job = str(index_pdf(pdf, capsys)["job"])
    ids = [b["id"] for b in open_job(job).blocks() if b["kind"] == "table"]
    commands = [
        ["page", job, "--page", "1"],
        ["page", job, "--page", "2"],
        ["section", job, "s1"],
        ["table", job],
        *(["table", job, table_id] for table_id in ids),
    ]
    before = [call(argv, capsys) for argv in commands]
    assert all(code == 0 for code, _, _ in before)
    pdf.unlink()
    assert [call(argv, capsys) for argv in commands] == before


# ---- Cursors through a 40-row table -----------------------------------------------------------


def _idr(value: int) -> str:
    """Indonesian format of cents-free amounts: 12500000 -> 12.500.000,00."""
    return f"{value:,}".replace(",", ".") + ",00"


def _transaction(i: int) -> tuple[str, str, str, str, str]:
    day = f"{1 + i % 28:02d}/12/2026"
    return (
        day,
        f"Transaksi contoh {i}",
        _idr(1000 * i),
        _idr(250 * (i + 1)),
        _idr(10_000 + 137 * i),
    )


def long_statement(path: Path) -> Path:
    """One page: a title, a header row and 39 data rows, a paragraph below. All invented."""
    xs = STATEMENT_TRANSACTION_X
    runs = [Text(40, 50, "Mutasi Rekening Contoh", "hebo", 12)]
    runs += table_row(80, xs, ("Tanggal", "Keterangan", "Debit", "Kredit", "Saldo"), "hebo")
    for i in range(ROWS - 1):
        runs += table_row(94 + 12 * i, xs, _transaction(i + 1))
    notes = (
        "Catatan: laporan ini dibuat untuk pengujian dan tidak memuat data nasabah",
        "yang sebenarnya. Semua nama, tanggal dan angka di halaman ini adalah contoh",
    )
    runs += [Text(40, 620 + 11 * i, line, size=8) for i, line in enumerate(notes)]
    return make_pdf(path, [runs], width=STATEMENT_SIZE[0], height=STATEMENT_SIZE[1])


def _follow(argv: list[str], capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    """Every output of a command followed through its cursors; each stays within the budget."""
    outputs: list[dict[str, Any]] = []
    command = [*argv, "--max-tokens", str(BUDGET)]
    while True:
        code, out, doc = call(command, capsys)
        assert code == 0
        assert len(out) / 4 <= BUDGET
        outputs.append(doc)
        if not doc.get("next"):
            assert doc["truncated"] is False
            return outputs
        assert doc["truncated"] is True
        command = [*argv, "--cursor", str(doc["next"]), "--max-tokens", str(BUDGET)]
        assert len(outputs) < 100


def test_page_cursors_return_every_table_row_once(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = index_pdf(long_statement(tmp_path / "long.pdf"), capsys)
    assert summary["table_blocks"] == 1
    job = str(summary["job"])
    block = _table_block(job, 1)
    assert (block["table"] or {})["rows"] == ROWS
    outputs = _follow(["page", job, "--page", "1"], capsys)
    assert len(outputs) >= 4  # the page really needed its cursors
    shown = [doc for doc in outputs if doc.get("tables")]
    rows: list[dict[str, Any]] = []
    for doc in shown:
        (entry,) = doc["tables"]
        assert entry["id"] == block["id"]
        assert all(list(row) == TRANSACTION_FIELDS for row in entry["rows"])  # fields repeated
        rows += entry["rows"]
    expected = [dict(zip(TRANSACTION_FIELDS, _transaction(i), strict=True)) for i in range(1, ROWS)]
    assert rows == expected  # 39 data rows, each once, in order
    assert len(shown) >= 3
    for doc in shown[:-1]:
        assert doc["partial"]  # a table cut between rows names its block
        assert str(block["id"]) in str(doc["partial"])
    others = [str(b["id"]) for doc in outputs for b in doc["blocks"] if b["kind"] != "table"]
    assert len(others) == len(set(others)) == 2  # the title and the paragraph, once each


def test_table_cursors_return_every_cell_once(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(index_pdf(long_statement(tmp_path / "long.pdf"), capsys)["job"])
    block = _table_block(job, 1)
    outputs = _follow(["table", job, block["id"]], capsys)
    assert len(outputs) >= 3
    cells = [cell for doc in outputs for cell in doc["cells"]]
    stored = (block["table"] or {})["cells"]
    assert [(c["row"], c["col"], c["text"]) for c in cells] == [
        (c["row"] + 1, c["col"] + 1, c["text"]) for c in stored
    ]
    assert len(cells) == ROWS * 5
    assert all(list(doc["columns"]) == TRANSACTION_FIELDS for doc in outputs)
    counts = [str(doc["count"]) for doc in outputs]
    assert counts[-1].endswith(f"of {ROWS} total")
