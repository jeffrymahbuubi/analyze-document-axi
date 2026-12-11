from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import (
    EXTRACT_SCHEMA,
    Block,
    PageRecord,
    est_tokens,
    write_json,
)
from helpers import (
    STATEMENT_HOLDINGS,
    STATEMENT_TRANSACTIONS,
    make_block,
    make_job,
    make_table_block,
)

JOB = "0123456789abcdef"
HOLDINGS_HEAD = [
    ("Efek", "Jumlah", "Biaya", "Nilai Pasar", "Untung"),
    ("Security", "Unit", "Cost", "Market Value", "Gain/Loss"),
]
TRANSACTIONS_HEAD = ("Tanggal", "Keterangan", "Debit", "Kredit", "Saldo")


@pytest.fixture(autouse=True)
def _register(monkeypatch: pytest.MonkeyPatch) -> None:
    """The lead registers `table` in `commands/__init__.py` later; tests do it for themselves."""
    monkeypatch.setitem(COMMANDS, "table", "analyze_document_axi.commands.table")


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, Any]:
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip())


def _pages(count: int) -> list[PageRecord]:
    return [
        {
            "page": n,
            "label": None if n < 3 else str(n - 2),
            "width": 432,
            "height": 648,
            "rotation": 0,
            "blocks": 0,
        }
        for n in range(1, count + 1)
    ]


def _job(home: Path, blocks: list[Block], pages: int = 8) -> None:
    records = _pages(pages)
    for record in records:
        record["blocks"] = sum(1 for b in blocks if b["page"] == record["page"])
    make_job(home, pages=records, blocks=blocks)


def _statement() -> list[Block]:
    """Blocks: a text block, the 9x5 table of page 1, the 6x5 table of page 2."""
    holdings = [
        *HOLDINGS_HEAD,
        ("Reksa Dana", "", "", "", ""),
        *STATEMENT_HOLDINGS[:2],
        ("Saham dan Deposito", "", "", "", ""),
        *STATEMENT_HOLDINGS[2:],
        ("Total", "", "52.000.000,00", "52.862.500,00", "862.500,00"),
    ]
    return [
        make_block(1, 0, "Laporan Portofolio"),
        make_table_block(1, 1, holdings, header_rows=2),
        make_table_block(2, 0, [TRANSACTIONS_HEAD, *STATEMENT_TRANSACTIONS], header_rows=1),
    ]


def _ids(blocks: list[Block]) -> list[str]:
    return [b["id"] for b in blocks if b["kind"] == "table"]


def _long_table(rows: int = 60) -> list[Block]:
    body = [
        (f"{i:02d}/12/2026", f"Transaksi nomor {i}", f"{i * 1000},00", "0,00", f"{i * 1500},00")
        for i in range(1, rows)
    ]
    return [
        make_block(3, 0, "Intro"),
        make_table_block(3, 1, [TRANSACTIONS_HEAD, *body], header_rows=1),
        make_table_block(4, 0, [TRANSACTIONS_HEAD, *body[:3]], header_rows=1),
    ]


# --- list form -----------------------------------------------------------------------------------


def test_list_the_tables_of_a_document(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _statement()
    _job(home, blocks)
    first, second = _ids(blocks)
    code, _, doc = _run(["table", JOB], capsys)
    assert code == 0
    assert list(doc) == ["job", "file", "source", "count", "tables", "help"]
    assert doc["job"] == JOB
    assert doc["file"] == "book.pdf"
    assert doc["source"] == str((home / "jobs" / JOB / "blocks.json").absolute())
    assert Path(doc["source"]).is_file()
    assert doc["count"] == "2 of 2 total"
    assert doc["tables"] == [
        {
            "id": first,
            "page": 1,
            "rows": 9,
            "cols": 5,
            "columns": doc["tables"][0]["columns"],  # checked below
        },
        {
            "id": second,
            "page": 2,
            "rows": 6,
            "cols": 5,
            "columns": "Tanggal | Keterangan | Debit | Kredit | Saldo",
        },
    ]
    names = doc["tables"][0]["columns"]
    assert len(names) == 60  # the five joined names are longer than 60 characters
    assert names.startswith("Efek Security | Jumlah Unit | Biaya Cost | Nilai Pasar")
    assert any(f"table {JOB} {first}" in line for line in doc["help"])


def test_long_column_list_is_cut_to_60_characters(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wide = [
        tuple(f"Column number {c} with a long name" for c in range(5)),
        tuple("1,00" for _ in range(5)),
    ]
    _job(home, [make_table_block(1, 0, wide, header_rows=1)])
    _, _, doc = _run(["table", JOB], capsys)
    text = doc["tables"][0]["columns"]
    assert len(text) == 60
    assert text.startswith("Column number 0 with a long name | Column number 1")


def test_duplicate_and_empty_column_names_are_unique(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [("R1", "", "R2", "R1"), ("1,00", "2,00", "3,00", "4,00")]
    _job(home, [make_table_block(1, 0, rows, header_rows=1)])
    _, _, doc = _run(["table", JOB], capsys)
    assert doc["tables"][0]["columns"] == "R1 | c2 | R2 | R1 (4)"


def test_no_tables_is_an_empty_state(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, [make_block(1, 0, "Just text")])
    code, _, doc = _run(["table", JOB], capsys)
    assert code == 0
    assert "0 tables" in doc["message"]
    assert "tables" not in doc
    assert any(f"page {JOB} --page 1" in line for line in doc["help"])
    assert not any("index <pdf>" in line for line in doc["help"])


def test_empty_state_of_an_older_schema_points_to_index(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = make_job(home, pages=_pages(1), blocks=[make_block(1, 0, "Just text")])
    write_json(job.path("manifest"), {**job.manifest(), "extract_schema": EXTRACT_SCHEMA - 1})
    code, _, doc = _run(["table", JOB], capsys)
    assert code == 0
    assert "0 tables" in doc["message"]
    assert any(f"page {JOB} --page 1" in line for line in doc["help"])
    assert any("index <pdf>" in line for line in doc["help"])


def test_table_list_paged(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = [
        make_table_block(n, 0, [("Name", "Amount"), (f"Item {n}", "1,00")], header_rows=1)
        for n in range(1, 26)
    ]
    _job(home, blocks, pages=25)
    code, _, doc = _run(["table", JOB, "--limit", "10"], capsys)
    assert code == 0
    assert doc["count"] == "10 of 25 total"
    assert [t["page"] for t in doc["tables"]] == list(range(1, 11))
    assert any(f"table {JOB} --limit 10 --offset 10" in line for line in doc["help"])

    code, _, later = _run(["table", JOB, "--limit", "10", "--offset", "20"], capsys)
    assert code == 0
    assert later["count"] == "5 of 25 total"
    assert [t["page"] for t in later["tables"]] == list(range(21, 26))
    assert not any("--offset" in line for line in later["help"])

    code, _, past = _run(["table", JOB, "--offset", "40"], capsys)
    assert code == 0
    assert "0 tables from offset 40" in past["message"]


def test_list_drops_rows_that_do_not_fit_the_budget(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = [
        make_table_block(n, 0, [("Name", "Amount"), (f"Item {n}", "1,00")], header_rows=1)
        for n in range(1, 61)
    ]
    _job(home, blocks, pages=60)
    _, out, doc = _run(["table", JOB, "--max-tokens", "500"], capsys)
    assert est_tokens(out) <= 500
    shown = len(doc["tables"])
    assert doc["count"] == f"{shown} of 60 total"
    assert shown < 60
    assert any(f"--offset {shown}" in line for line in doc["help"])


# --- one table -----------------------------------------------------------------------------------


def test_cells_of_a_transactions_table(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _statement()
    _job(home, blocks)
    block = blocks[2]
    code, _, doc = _run(["table", JOB, block["id"]], capsys)
    assert code == 0
    assert list(doc) == [
        "job",
        "file",
        "table",
        "page",
        "label",
        "bbox",
        "size",
        "header_rows",
        "columns",
        "source",
        "count",
        "truncated",
        "cells",
        "help",
    ]
    assert doc["table"] == block["id"]
    assert doc["page"] == 2
    assert doc["label"] is None
    assert doc["bbox"] == ",".join(f"{round(v, 1):g}" for v in block["bbox"])
    assert doc["size"] == "6x5"
    assert doc["header_rows"] == 1
    assert doc["columns"] == list(TRANSACTIONS_HEAD)
    assert doc["source"] == str((home / "jobs" / JOB / "blocks.json").absolute())
    assert doc["count"] == "6 of 6 total"
    assert doc["truncated"] is False
    assert "next" not in doc
    assert len(doc["cells"]) == 30
    assert list(doc["cells"][0]) == ["row", "col", "span", "bbox", "text"]
    assert [(c["row"], c["col"]) for c in doc["cells"]] == [
        (r, c) for r in range(1, 7) for c in range(1, 6)
    ]
    assert [c["text"] for c in doc["cells"][:5]] == list(TRANSACTIONS_HEAD)  # header rows included
    assert any(f"page {JOB} --page 2" in line for line in doc["help"])
    assert any(f"table {JOB}" in line for line in doc["help"])


def test_page_label_is_given(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    block = make_table_block(5, 0, [("Name", "Amount"), ("Alpha", "1,00")], header_rows=1)
    _job(home, [block])
    _, _, doc = _run(["table", JOB, block["id"]], capsys)
    assert doc["page"] == 5
    assert doc["label"] == "3"


def test_citing_one_value(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _statement()
    _job(home, blocks)
    block = blocks[2]
    _, _, doc = _run(["table", JOB, block["id"]], capsys)
    cell = next(c for c in doc["cells"] if (c["row"], c["col"]) == (4, 5))
    assert cell["text"] == "2.604.166,67"
    assert cell["span"] == 1
    x0, y0, x1, y1 = (float(v) for v in cell["bbox"].split(","))
    bx0, by0, bx1, by1 = block["bbox"]
    assert bx0 <= x0 < x1 <= bx1
    assert by0 <= y0 < y1 <= by1
    assert doc["table"] == block["id"]
    assert doc["page"] == 2


def test_amount_stays_text(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    block = make_table_block(1, 0, [("Name", "Amount"), ("Alpha", "12.500.000,00")], header_rows=1)
    _job(home, [block])
    _, _, doc = _run(["table", JOB, block["id"]], capsys)
    assert doc["cells"][-1]["text"] == "12.500.000,00"


def test_empty_cell_has_no_entry(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = [("Name", "Note", "Amount"), ("Alpha", "", "1,00"), ("Beta", "paid", "2,00")]
    block = make_table_block(1, 0, rows, header_rows=1)
    _job(home, [block])
    _, _, doc = _run(["table", JOB, block["id"]], capsys)
    assert doc["count"] == "3 of 3 total"
    assert len(doc["cells"]) == 8
    assert (2, 2) not in [(c["row"], c["col"]) for c in doc["cells"]]


def test_unknown_block_id(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _statement())
    code, _, doc = _run(["table", JOB, "b000000000000"], capsys)
    assert code == 1
    assert "b000000000000" in doc["error"]
    assert any(f"table {JOB}" in line for line in doc["help"])


def test_block_of_another_kind(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    text = make_block(7, 0, "Plain paragraph")
    _job(home, [text, *_statement()])
    code, _, doc = _run(["table", JOB, text["id"]], capsys)
    assert code == 1
    assert "text" in doc["error"]
    assert any(f"page {JOB} --page 7" in line for line in doc["help"])


# --- budget and cursor ---------------------------------------------------------------------------


def _stored_cells(block: Block) -> list[tuple[int, int, str]]:
    assert block["table"] is not None
    return [(c["row"] + 1, c["col"] + 1, c["text"]) for c in block["table"]["cells"]]


def test_long_table_is_capped_and_continued_by_row(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _long_table(60)
    _job(home, blocks)
    block = blocks[1]
    index = 1
    argv = ["table", JOB, block["id"], "--max-tokens", "500"]
    collected: list[tuple[int, int, str]] = []
    outputs = 0
    cursor: str | None = None
    while True:
        code, out, doc = _run(argv + (["--cursor", cursor] if cursor else []), capsys)
        assert code == 0
        assert est_tokens(out + "\n") <= 500
        outputs += 1
        collected += [(c["row"], c["col"], c["text"]) for c in doc["cells"]]
        shown_rows = int(doc["count"].split(" ")[0])
        assert shown_rows >= 1
        assert doc["count"].endswith(" of 60 total")
        if not doc["truncated"]:
            assert "next" not in doc
            break
        following: str = doc["next"]
        cursor = following
        assert following.startswith(f"c{index}.")
        assert any(
            f"--cursor {following}" in line and "--max-tokens 500" in line for line in doc["help"]
        )
    assert outputs > 1
    assert collected == _stored_cells(block)


def test_cursor_starts_at_the_named_row(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _long_table(20)
    _job(home, blocks)
    code, _, doc = _run(["table", JOB, blocks[1]["id"], "--cursor", "c1.7"], capsys)
    assert code == 0
    assert doc["cells"][0]["row"] == 8
    assert doc["count"] == "13 of 20 total"
    assert doc["truncated"] is False


def test_row_larger_than_the_budget_is_shown_whole(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    huge = "very long note " * 200
    rows = [("Name", "Note"), ("Alpha", huge.strip()), ("Beta", "short")]
    block = make_table_block(1, 0, rows, header_rows=1)
    _job(home, [block])
    _, _, doc = _run(["table", JOB, block["id"], "--cursor", "c0.1", "--max-tokens", "500"], capsys)
    assert doc["count"] == "1 of 3 total"
    assert doc["truncated"] is True
    assert doc["next"] == "c0.2"
    assert [c["row"] for c in doc["cells"]] == [2, 2]
    assert doc["cells"][1]["text"] == huge.strip()


@pytest.mark.parametrize("cursor", ["c0.0", "c2.0", "c1.99", "1.2", "row 3"])
def test_bad_cursors_are_usage_errors(
    cursor: str, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _long_table(10)
    _job(home, blocks)
    code, _, doc = _run(["table", JOB, blocks[1]["id"], "--cursor", cursor], capsys)
    assert code == 2
    assert "error" in doc
    assert doc["help"]


def test_cursor_without_a_block_id(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _long_table(10))
    code, _, doc = _run(["table", JOB, "--cursor", "c12.3"], capsys)
    assert code == 2
    assert "block id" in doc["error"]


@pytest.mark.parametrize("flags", [["--limit", "5"], ["--offset", "1"]])
def test_limit_and_offset_need_the_list_form(
    flags: list[str], home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _long_table(10)
    _job(home, blocks)
    code, _, doc = _run(["table", JOB, blocks[1]["id"], *flags], capsys)
    assert code == 2
    assert "error" in doc


# --- help ----------------------------------------------------------------------------------------


def test_help_has_one_to_three_examples(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, doc = _run(["table", "--help"], capsys)
    assert code == 0
    assert doc["command"] == "table"
    assert 1 <= len(doc["examples"]) <= 3
    assert all(line.startswith("analyze-document-axi table") for line in doc["examples"])
    flags = [f["flag"] for f in doc["flags"]]
    assert any(f.startswith("--cursor") for f in flags)
    assert any(f.startswith("--limit") for f in flags)
    assert any(f.startswith("--offset") for f in flags)
    assert any("block_id" in f for f in flags)
