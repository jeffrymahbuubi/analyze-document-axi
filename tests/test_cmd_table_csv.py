"""`table <job> <block-id> --csv FILE`: the CSV requirements, on invented data only."""

import csv
import io
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block, PageRecord
from analyze_document_axi.store import open_job
from epub_helpers import make_epub
from helpers import (
    STATEMENT_TRANSACTIONS,
    make_block,
    make_job,
    make_table_block,
    run_cli,
)
from test_table_layouts import index_pdf, statement_pdf

JOB = "0123456789abcdef"
HEAD = ("Tanggal", "Keterangan", "Debit", "Kredit", "Saldo")
ROWS = [HEAD, *STATEMENT_TRANSACTIONS]
KEYS = [
    "job",
    "file",
    "table",
    "page",
    "label",
    "bbox",
    "size",
    "header_rows",
    "columns",
    "csv",
    "status",
    "records",
    "fields",
    "guarded",
    "source",
]


def _pages(count: int) -> list[PageRecord]:
    return [
        {"page": n, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 0}
        for n in range(1, count + 1)
    ]


def _store(home: Path, blocks: list[Block], job_id: str = JOB) -> None:
    pages = _pages(2)
    for record in pages:
        record["blocks"] = sum(1 for b in blocks if b["page"] == record["page"])
    make_job(home, pages=pages, blocks=blocks, job_id=job_id)


def _table_block(rows: list[tuple[str, ...]] | list[list[str]], header_rows: int = 1) -> Block:
    return make_table_block(2, 0, rows, header_rows=header_rows)


def _read(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, Any]:
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip())


@pytest.fixture
def table_job(home: Path) -> Block:
    block = _table_block(ROWS)
    _store(home, [make_block(1, 0, "Mutasi Rekening"), block])
    return block


def _help_lines(data: Any) -> list[str]:
    return [str(line) for line in data["help"]]


# --- the transactions table ----------------------------------------------------------------------


def test_transactions_table_to_a_csv_file(
    table_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "t.csv"
    code, out, data = _run(["table", JOB, table_job["id"], "--csv", str(target)], capsys)
    assert code == 0
    assert list(data) == [*KEYS, "help"]
    assert "cells" not in data and "count" not in data and "truncated" not in data
    assert data["size"] == "6x5" and data["header_rows"] == 1
    assert data["status"] == "written"
    assert (data["records"], data["fields"], data["guarded"]) == (6, 30, 0)
    assert data["csv"] == str(target.absolute())
    assert data["table"] == table_job["id"] and data["page"] == 2
    parsed = _read(target)
    assert parsed == [list(r) for r in ROWS]
    assert data["columns"] == list(HEAD)
    assert "cells[" not in out


def test_record_n_field_m_is_the_cell_the_table_command_prints(
    table_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "t.csv"
    assert cli.run(["table", JOB, table_job["id"], "--csv", str(target)]) == 0
    capsys.readouterr()
    _, _, shown = _run(["table", JOB, table_job["id"]], capsys)
    parsed = _read(target)
    assert shown["cells"]
    for cell in shown["cells"]:
        assert parsed[cell["row"] - 1][cell["col"] - 1] == cell["text"]
    assert parsed[3][4] == "2.604.166,67"  # cited as r4c5


def test_second_run_is_already_up_to_date_and_keeps_the_file(
    table_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "t.csv"
    argv = ["table", JOB, table_job["id"], "--csv", str(target)]
    _run(argv, capsys)
    os.utime(target, (1_000_000_000, 1_000_000_000))
    before = target.stat().st_mtime_ns
    code, _, data = _run(argv, capsys)
    assert code == 0 and data["status"] == "already up to date"
    assert target.stat().st_mtime_ns == before


def test_missing_folders_are_created_and_an_existing_file_is_replaced(
    table_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "out" / "tables" / "t1.csv"
    code, _, data = _run(["table", JOB, table_job["id"], "--csv", str(target)], capsys)
    assert code == 0 and data["status"] == "written" and target.is_file()
    target.write_text("old,content\r\n", encoding="utf-8")
    code, _, data = _run(["table", JOB, table_job["id"], "--csv", str(target)], capsys)
    assert code == 0 and data["status"] == "written"
    assert _read(target) == [list(r) for r in ROWS]
    assert sorted(p.name for p in target.parent.iterdir()) == ["t1.csv"]


def test_a_relative_target_is_reported_as_an_absolute_path(
    table_job: Block,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    code, _, data = _run(["table", JOB, table_job["id"], "--csv", "rel/t.csv"], capsys)
    assert code == 0
    assert data["csv"] == str((tmp_path / "rel" / "t.csv").absolute())
    assert (tmp_path / "rel" / "t.csv").is_file()


def test_target_that_is_a_folder_exits_1(
    table_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "d.csv"
    folder.mkdir()
    code, _, data = _run(["table", JOB, table_job["id"], "--csv", str(folder)], capsys)
    assert code == 1
    assert "is a folder, not a file" in data["error"]
    assert list(folder.iterdir()) == []


def test_target_below_a_file_exits_1(
    table_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "plain").write_text("x", encoding="utf-8")
    code, _, data = _run(
        ["table", JOB, table_job["id"], "--csv", str(tmp_path / "plain" / "t.csv")], capsys
    )
    assert code == 1 and "cannot write" in data["error"]


# --- usage errors and refusals write nothing -----------------------------------------------------


def test_other_file_type_exits_2_and_writes_nothing(
    table_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "results.txt"
    code, _, data = _run(["table", JOB, table_job["id"], "--csv", str(target)], capsys)
    assert code == 2 and ".csv" in data["error"]
    assert not target.exists()


def test_the_csv_ending_is_compared_in_lower_case(
    table_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "T.CSV"
    code, _, _ = _run(["table", JOB, table_job["id"], "--csv", str(target)], capsys)
    assert code == 0 and target.is_file()


def test_csv_without_a_block_id_exits_2_and_the_help_lists_the_tables(
    table_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "t.csv"
    code, out, data = _run(["table", JOB, "--csv", str(target)], capsys)
    assert code == 2 and data["error"] == "--csv needs a table block id"
    assert f"table {JOB}`" in out
    assert not target.exists()


def test_csv_with_a_cursor_exits_2(
    table_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "t.csv"
    argv = ["table", JOB, table_job["id"], "--csv", str(target), "--cursor", "c12.3"]
    code, _, data = _run(argv, capsys)
    assert code == 2 and data["error"] == "--csv and --cursor cannot be combined"
    assert not target.exists()


def test_raw_without_csv_exits_2(table_job: Block, capsys: pytest.CaptureFixture[str]) -> None:
    code, _, data = _run(["table", JOB, table_job["id"], "--raw"], capsys)
    assert code == 2 and data["error"] == "--raw needs --csv"
    code, _, _ = _run(["table", JOB, "--raw"], capsys)
    assert code == 2


def test_usage_errors_happen_before_the_job_is_read(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, _ = _run(["table", "ffff0000", "--csv", str(tmp_path / "t.csv")], capsys)
    assert code == 2
    assert not (home / "jobs").exists()


def test_a_block_that_is_not_a_table_exits_1_and_writes_nothing(
    table_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paragraph = next(b for b in open_job(JOB).blocks() if b["kind"] != "table")
    target = tmp_path / "t.csv"
    code, _, data = _run(["table", JOB, paragraph["id"], "--csv", str(target)], capsys)
    assert code == 1 and "not a table" in data["error"]
    assert not target.exists()


def test_an_unknown_block_exits_1_and_writes_nothing(
    table_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "t.csv"
    code, _, _ = _run(["table", JOB, "0" * 13, "--csv", str(target)], capsys)
    assert code == 1 and not target.exists()


# --- the formula guard ---------------------------------------------------------------------------


@pytest.fixture
def risky_job(home: Path) -> Block:
    rows = [
        ("Item", "Note"),
        ("=1+1", "-1.250,00"),
        ("@handle", "+62 812-0000-0000"),
        ("ok", "-"),
    ]
    block = _table_block(rows)
    _store(home, [block])
    return block


def test_guarded_cells_are_counted_and_a_raw_help_line_is_given(
    risky_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "t.csv"
    code, _, data = _run(["table", JOB, risky_job["id"], "--csv", str(target)], capsys)
    assert code == 0 and data["guarded"] == 2
    assert _read(target) == [
        ["Item", "Note"],
        ["'=1+1", "-1.250,00"],
        ["'@handle", "+62 812-0000-0000"],
        ["ok", "-"],
    ]
    lines = _help_lines(data)
    assert lines[0] == (
        f"Run `analyze-document-axi table {JOB} {risky_job['id']} --csv {target} --raw` "
        "to write the 2 guarded cells as stored"
    )
    assert len(lines) == 4


def test_raw_writes_every_cell_as_stored(
    risky_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "t.csv"
    code, _, data = _run(["table", JOB, risky_job["id"], "--csv", str(target), "--raw"], capsys)
    assert code == 0 and data["guarded"] == 0
    assert _read(target)[1] == ["=1+1", "-1.250,00"]
    assert not any("--raw" in line for line in _help_lines(data))
    assert len(_help_lines(data)) == 3


def test_the_raw_help_line_is_absent_when_nothing_is_guarded(
    table_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, data = _run(["table", JOB, table_job["id"], "--csv", str(tmp_path / "t.csv")], capsys)
    assert code == 0 and data["guarded"] == 0
    assert not any("--raw" in line for line in _help_lines(data))
    assert len(_help_lines(data)) == 3


def test_a_raw_file_after_a_guarded_one_replaces_it(
    risky_job: Block, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "t.csv"
    _run(["table", JOB, risky_job["id"], "--csv", str(target)], capsys)
    _, _, data = _run(["table", JOB, risky_job["id"], "--csv", str(target), "--raw"], capsys)
    assert data["status"] == "written"


# --- caption, redacted and EPUB jobs -------------------------------------------------------------


def test_a_caption_that_names_the_table_adds_name_and_caption(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = _table_block(ROWS)
    caption = make_block(2, 1, "Table 1. Mutasi", kind="caption")
    caption["caption"] = {
        "type": "table",
        "name": "Table 1",
        "number": "1",
        "target": table["id"],
        "target_page": 2,
    }
    _store(home, [table, caption])
    code, _, data = _run(["table", JOB, table["id"], "--csv", str(tmp_path / "t.csv")], capsys)
    assert code == 0
    assert (data["name"], data["caption"]) == ("Table 1", caption["id"])
    keys = list(data)
    assert keys.index("columns") < keys.index("name") < keys.index("csv")


def test_a_redacted_job_gives_placeholders_and_no_detected_value(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    name = "Budi Contoh"
    rows = [
        ["Tanggal", "Keterangan", "Saldo"],
        ["01/12", f"TRANSFER KE {name.upper()}", "1.250.000,00"],
    ]
    blocks = [
        make_block(1, 0, f"Nasabah: {name}"),
        make_table_block(1, 1, rows, header_rows=1, top=200),
    ]
    make_job(home, pages=_pages(1), blocks=blocks, job_id=JOB, file="statement.pdf")
    code, _, data = _run(["redact", JOB], capsys)
    assert code == 0
    redacted = str(data["redacted_job"])
    block = next(b for b in open_job(redacted).blocks() if b["kind"] == "table")
    target = tmp_path / "t.csv"
    code, _, shown = _run(["table", redacted, block["id"], "--csv", str(target)], capsys)
    assert code == 0 and shown["job"] == redacted
    text = target.read_text(encoding="utf-8")
    assert "<PERSON_1>" in text
    assert name.upper() not in text and name not in text
    assert _read(target)[1][2] == "1.250.000,00"


EPUB_TABLE = (
    "<table><thead><tr><th>Tool</th><th colspan='2'>Strength</th></tr></thead><tbody>"
    "<tr><td>Alpha</td><td>fast</td><td>cheap</td></tr>"
    "<tr><td>Beta</td><td>slow</td><td>solid</td></tr>"
    "<tr><td>Gamma</td><td>wide</td><td>=1+1</td></tr></tbody></table>"
)


def test_an_epub_table_with_a_colspan_gives_full_records(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    book = make_epub(
        tmp_path / "book.epub", {"a.xhtml": f"<h1>Tools</h1><p>Intro.</p>{EPUB_TABLE}"}
    )
    code, summary = run_cli(["index", str(book)], capsys)
    assert code == 0
    job = str(summary["job"])
    block = next(b for b in open_job(job).blocks() if b["kind"] == "table")
    table = block["table"]
    assert table is not None
    target = tmp_path / "epub.csv"
    code, _, data = _run(["table", job, block["id"], "--csv", str(target)], capsys)
    assert code == 0
    parsed = _read(target)
    assert len(parsed) == table["rows"] == data["records"]
    assert {len(r) for r in parsed} == {table["cols"]} and table["cols"] == 3
    assert parsed[0] == ["Tool", "Strength", ""]
    assert parsed[3][2] == "'=1+1" and data["guarded"] == 1


def test_the_command_works_after_the_pdf_was_deleted_and_loads_no_pdf_library(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = statement_pdf(tmp_path / "statement.pdf")
    summary = index_pdf(pdf, capsys)
    job = str(summary["job"])
    block = next(b for b in open_job(job).blocks() if b["kind"] == "table" and b["page"] == 2)
    pdf.unlink()
    target = tmp_path / "from-pdf.csv"
    script = (
        "import sys\n"
        "from analyze_document_axi import cli\n"
        f"status = cli.run(['table', {job!r}, {block['id']!r}, '--csv', {str(target)!r}])\n"
        "print('EXIT', status)\n"
        "print('PYMUPDF', 'pymupdf' in sys.modules or 'fitz' in sys.modules)\n"
    )
    result = subprocess.run(  # noqa: S603 - our own interpreter, a fixed script
        [sys.executable, "-I", "-c", script],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PYTHONPATH": "", "ANALYZE_DOCUMENT_AXI_HOME": str(home)},
    )
    assert "EXIT 0" in result.stdout, result.stderr
    assert "PYMUPDF False" in result.stdout
    parsed = list(csv.reader(io.StringIO(target.read_text(encoding="utf-8"), newline="")))
    assert len(parsed) == 6 and parsed[0][0] == "Tanggal"
    assert parsed[-1][0] == "10/12/2026"


# --- the earlier forms stay the same -------------------------------------------------------------


def test_help_shows_both_flags_and_three_examples(capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["table", "--help"], capsys)
    assert code == 0
    flags = {row["flag"]: row["help"] for row in doc["flags"]}
    assert "--csv FILE" in flags and "--raw" in flags
    assert len(doc["examples"]) == 3
    assert all(line.startswith("analyze-document-axi table") for line in doc["examples"])
    assert doc["examples"][2].endswith("--csv results.csv")
