"""Table blocks in `page` and `section` outputs: pointer row, `tables` entries, cuts and cursors.

All data is invented; blocks come from `make_table_block`, jobs from `make_job`.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block, PageRecord, Section, est_tokens
from analyze_document_axi.view import (
    Fit,
    Shown,
    block_text,
    fit_view,
    make_entry,
    table_entries,
    view_fields,
)
from helpers import make_block, make_job, make_table_block, run_cli

JOB = "0123456789abcdef"

HEAD = [
    ("Efek", "Jumlah Unit", "Nilai Beli", "Nilai Pasar", "Laba/Rugi"),
    ("Security", "Units", "Cost", "Market Value", "Gain/Loss"),
]
BODY = [
    ("Reksa Dana", "", "", "", ""),
    ("Fund Melati", "1.250,00", "12.500.000,00", "13.125.000,00", "625.000,00"),
    ("Bond Seri A", "10,00", "10.000.000,00", "10.150.000,00", "150.000,00"),
    ("Saham dan Deposito", "", "", "", ""),
    ("Stock Contoh", "300,00", "4.500.000,00", "4.275.000,00", "-225.000,00"),
    ("Deposit 3M", "1,00", "25.000.000,00", "25.312.500,00", "312.500,00"),
    ("Total", "", "52.000.000,00", "52.862.500,00", "862.500,00"),
]


def _holdings(page: int = 1, order: int = 1) -> Block:
    return make_table_block(page, order, [*HEAD, *BODY], header_rows=2)


def _long_table(rows: int = 40, page: int = 1, order: int = 1) -> Block:
    data = [(f"Item {i:02d}", f"{i * 125},50", f"{i * 1000}.000,00") for i in range(1, rows)]
    return make_table_block(page, order, [("Name", "Qty", "Amount"), *data], header_rows=1)


def _pages(count: int) -> list[PageRecord]:
    return [
        {"page": n, "label": str(n), "width": 595, "height": 842, "rotation": 0, "blocks": 0}
        for n in range(1, count + 1)
    ]


def _job(home: Path, blocks: list[Block], sections: Sequence[Section] = ()) -> None:
    pages = _pages(max(b["page"] for b in blocks))
    for record in pages:
        record["blocks"] = sum(1 for b in blocks if b["page"] == record["page"])
    make_job(
        home,
        pages=pages,
        blocks=blocks,
        sections=sections,
        toc_source="bookmarks" if sections else "none",
    )


def _section(blocks: list[Block]) -> Section:
    return {
        "id": "s1",
        "level": 1,
        "title": "Holdings",
        "parent": None,
        "page": 1,
        "label": "1",
        "source": "bookmark",
        "anchor": "matched",
        "start": 0,
        "end": len(blocks),
    }


def _without_table(block: Block) -> None:
    """Drop the `table` key, as a block of an older extraction has it."""
    cast(dict[str, Any], block).pop("table")


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, Any]:
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip())


def _fit(block: Block, first: int = 0, last: int | None = None) -> Fit:
    entry = make_entry(0, block)
    end = len(entry.lines) if last is None else last
    return Fit(shown=[Shown(entry=entry, first=first, last=end)], view_size=1, next=None)


# --- view.py: keys, whole table, part of a table, block without a table -------------------------


def test_fields_are_the_column_names_from_two_header_rows() -> None:
    (entry,) = table_entries(_fit(_holdings()))
    assert list(entry["rows"][0]) == [
        "Efek Security",
        "Jumlah Unit Units",
        "Nilai Beli Cost",
        "Nilai Pasar Market Value",
        "Laba/Rugi Gain/Loss",
    ]


def test_columns_without_a_header_are_c_n() -> None:
    block = make_table_block(1, 0, [("a", "1", "2"), ("b", "3", "4"), ("c", "5", "6")])
    (entry,) = table_entries(_fit(block))
    assert entry["header_rows"] == 0
    assert [list(r) for r in entry["rows"]] == [["c1", "c2", "c3"]] * 3
    assert entry["rows"][2] == {"c1": "c", "c2": "5", "c3": "6"}


def test_a_repeated_name_gets_its_column_number() -> None:
    rows = [("Name", "R1", "Total", "R1"), ("x", "1", "2", "3"), ("y", "4", "5", "6")]
    (entry,) = table_entries(_fit(make_table_block(1, 0, rows, header_rows=1)))
    assert list(entry["rows"][0]) == ["Name", "R1", "Total", "R1 (4)"]


def test_whole_table_has_all_data_rows_and_empty_cells_as_empty_strings() -> None:
    (entry,) = table_entries(_fit(_holdings()))
    assert entry["size"] == "9x5"
    assert entry["header_rows"] == 2
    assert entry["rows_shown"] == "1-9 of 9"
    assert len(entry["rows"]) == 7
    assert list(entry["rows"][0].values()) == ["Reksa Dana", "", "", "", ""]
    assert entry["rows"][1]["Nilai Beli Cost"] == "12.500.000,00"


def test_part_of_a_table_names_its_rows_and_keeps_the_fields() -> None:
    block = _holdings()
    (entry,) = table_entries(_fit(block, first=3, last=6))
    assert entry["rows_shown"] == "4-6 of 9"
    assert [r["Efek Security"] for r in entry["rows"]] == [
        "Fund Melati",
        "Bond Seri A",
        "Saham dan Deposito",
    ]
    (head,) = table_entries(_fit(block, first=0, last=3))
    assert head["rows_shown"] == "1-3 of 9"
    assert [r["Efek Security"] for r in head["rows"]] == ["Reksa Dana"]
    assert list(head["rows"][0]) == list(entry["rows"][0])


def test_part_that_ends_in_the_header_has_no_rows() -> None:
    (entry,) = table_entries(_fit(_holdings(), first=0, last=1))
    assert entry["rows"] == []
    assert entry["rows_shown"] == "1-1 of 9"


def test_block_without_the_table_key_reads_as_text() -> None:
    block = make_block(1, 0, "plain\ttext", kind="text")
    _without_table(block)
    shown = _fit(block).shown[0]
    assert block_text(shown) == "plain\ttext"
    assert table_entries(_fit(block)) == []


def test_block_text_of_a_table_is_the_pointer_even_for_a_part() -> None:
    block = _holdings()
    assert block_text(_fit(block).shown[0]) == "table 9x5, see tables"
    assert block_text(_fit(block, first=4, last=6).shown[0]) == "table 9x5, see tables"


def test_view_fields_puts_tables_after_blocks_and_only_when_a_table_is_shown() -> None:
    with_table = view_fields(_fit(_holdings()), [], 2)
    assert list(with_table) == ["count", "truncated", "hidden_furniture", "blocks", "tables"]
    plain = view_fields(_fit(make_block(1, 0, "text")), [], 0)
    assert "tables" not in plain


# --- page and section: scenarios of "Tables in page and section outputs" ------------------------


def _page_blocks() -> list[Block]:
    return [
        make_block(1, 0, "Laporan Portofolio", kind="heading", bbox=(72, 40, 300, 56)),
        _holdings(),
        make_block(1, 2, "Catatan di bawah tabel", bbox=(72, 400, 300, 412)),
    ]


def test_page_shows_the_pointer_row_and_a_tables_entry(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _page_blocks()
    _job(home, blocks)
    code, doc = run_cli(["page", JOB, "--page", "1"], capsys)
    assert code == 0
    assert list(doc)[-5:] == ["count", "truncated", "blocks", "tables", "help"]
    row = doc["blocks"][1]
    assert row["id"] == blocks[1]["id"]
    assert row["kind"] == "table"
    assert row["bbox"] == "72,100,512,206"
    assert row["text"] == "table 9x5, see tables"
    assert [r["text"] for r in doc["blocks"] if r["kind"] != "table"] == [
        "Laporan Portofolio",
        "Catatan di bawah tabel",
    ]
    (entry,) = doc["tables"]
    assert list(entry) == ["id", "size", "header_rows", "rows_shown", "rows"]
    assert entry["id"] == blocks[1]["id"]
    assert entry["size"] == "9x5"
    assert entry["header_rows"] == 2
    assert entry["rows_shown"] == "1-9 of 9"
    assert len(entry["rows"]) == 7
    assert all(len(r) == 5 for r in entry["rows"])


def test_amounts_decode_as_strings(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rows = [
        ("Name", "Amount", "Code"),
        ("a", "12.500.000,00", "007"),
        ("b", "1250", "-3"),
        ("c", "1,5", "0"),
    ]
    _job(home, [make_table_block(1, 0, rows, header_rows=1)])
    _, doc = run_cli(["page", JOB, "--page", "1"], capsys)
    values = [r["Amount"] for r in doc["tables"][0]["rows"]]
    assert values == ["12.500.000,00", "1250", "1,5"]
    assert all(isinstance(v, str) for v in values)
    assert [r["Code"] for r in doc["tables"][0]["rows"]] == ["007", "-3", "0"]


def test_page_without_a_table_has_no_tables_field(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, [make_block(1, 0, "Only text"), make_block(1, 1, "More text")])
    _, doc = run_cli(["page", JOB, "--page", "1"], capsys)
    assert "tables" not in doc
    assert not any("table" in line and "box per cell" in line for line in doc["help"])


def test_page_help_points_to_the_table_lookup_before_toc(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _page_blocks()
    _job(home, blocks)
    _, doc = run_cli(["page", JOB, "--page", "1"], capsys)
    lookup = f"Run `analyze-document-axi table {JOB} {blocks[1]['id']}` for a box per cell"
    assert lookup in doc["help"]
    toc = next(i for i, line in enumerate(doc["help"]) if "` for the table of contents" in line)
    assert doc["help"].index(lookup) < toc


def test_help_names_the_first_table_only(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    first, second = _holdings(1, 0), _long_table(6, 1, 1)
    _job(home, [first, second])
    _, doc = run_cli(["page", JOB, "--page", "1"], capsys)
    assert [e["id"] for e in doc["tables"]] == [first["id"], second["id"]]
    lines = [line for line in doc["help"] if "for a box per cell" in line]
    assert len(lines) == 1
    assert first["id"] in lines[0]


def test_section_shows_the_same_table(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _page_blocks()
    _job(home, blocks, [_section(blocks)])
    code, doc = run_cli(["section", JOB, "s1"], capsys)
    assert code == 0
    assert list(doc)[-5:] == ["count", "truncated", "blocks", "tables", "help"]
    row = doc["blocks"][1]
    assert (row["page"], row["label"], row["kind"]) == (1, "1", "table")
    assert row["text"] == "table 9x5, see tables"
    (entry,) = doc["tables"]
    assert (entry["size"], entry["header_rows"], entry["rows_shown"]) == ("9x5", 2, "1-9 of 9")
    assert len(entry["rows"]) == 7
    assert any(
        line == f"Run `analyze-document-axi table {JOB} {blocks[1]['id']}` for a box per cell"
        for line in doc["help"]
    )


def test_section_without_a_table_has_no_tables_field(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = [make_block(1, 0, "One"), make_block(1, 1, "Two")]
    _job(home, blocks, [_section(blocks)])
    _, doc = run_cli(["section", JOB, "s1"], capsys)
    assert "tables" not in doc


def test_columns_without_names_and_repeats_in_a_page_output(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [("", "R1", "", "R1"), ("x", "1", "2", "3"), ("y", "4", "5", "6"), ("z", "7", "8", "9")]
    _job(home, [make_table_block(1, 0, rows, header_rows=1)])
    _, doc = run_cli(["page", JOB, "--page", "1"], capsys)
    assert list(doc["tables"][0]["rows"][0]) == ["c1", "R1", "c3", "R1 (4)"]


# --- cuts: "A table is cut only between rows" ----------------------------------------------------


def test_table_larger_than_the_budget_is_cut_between_rows(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    block = _long_table(120)
    _job(home, [block])
    code, out, doc = _run(["page", JOB, "--page", "1", "--max-tokens", "500"], capsys)
    assert code == 0
    assert est_tokens(out) <= 500
    assert doc["truncated"] is True
    (entry,) = doc["tables"]
    shown = len(entry["rows"]) + 1  # the header row is line 1
    assert 1 < shown < 120
    assert entry["rows_shown"] == f"1-{shown} of 120"
    assert doc["partial"] == {"block": block["id"], "lines": f"1-{shown} of 120"}
    assert doc["next"] == f"c0.{shown}"
    assert doc["blocks"][0]["text"] == "table 120x3, see tables"


def test_continued_table_repeats_the_fields(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    block = _long_table(120)
    _job(home, [block])
    _, _, first = _run(["page", JOB, "--page", "1", "--max-tokens", "500"], capsys)
    cursor = first["next"]
    shown = len(first["tables"][0]["rows"]) + 1
    assert first["help"][0].endswith("to continue this page")
    _, out, more = _run(
        ["page", JOB, "--page", "1", "--cursor", cursor, "--max-tokens", "500"], capsys
    )
    assert est_tokens(out) <= 500
    (entry,) = more["tables"]
    assert list(entry["rows"][0]) == ["Name", "Qty", "Amount"]
    assert entry["rows"][0]["Name"] == f"Item {shown:02d}"
    assert entry["rows_shown"].startswith(f"{shown + 1}-")
    assert more["partial"]["block"] == block["id"]


def test_table_after_other_blocks_is_not_started_when_it_does_not_fit(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    texts = [
        make_block(1, i, f"Paragraph {i} " + "text " * 20, bbox=(72, 40 + i, 360, 52 + i))
        for i in range(3)
    ]
    table = _long_table(120, 1, 3)
    _job(home, [*texts, table])
    # a budget that holds the three paragraphs but not the table with them
    _, out, doc = _run(["page", JOB, "--page", "1", "--max-tokens", "500"], capsys)
    assert est_tokens(out) <= 500
    assert [r["id"] for r in doc["blocks"]] == [b["id"] for b in texts]
    assert "tables" not in doc
    assert "partial" not in doc
    assert doc["truncated"] is True
    assert doc["next"] == "c3.0"


def test_a_row_larger_than_the_budget_is_shown_whole(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [("Name", "Note"), ("a", "word " * 600), ("b", "2"), ("c", "3")]
    block = make_table_block(1, 0, rows, header_rows=1)
    _job(home, [block])
    code, out, doc = _run(["page", JOB, "--page", "1", "--max-tokens", "500"], capsys)
    assert code == 0
    assert est_tokens(out) > 500  # one row cannot be cut
    (entry,) = doc["tables"]
    assert len(entry["rows"]) == 1
    assert entry["rows"][0]["Note"] == "word " * 600
    assert entry["rows_shown"] == "1-2 of 4"
    assert doc["next"] == "c0.2"


def test_section_cuts_a_table_between_rows_too(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = [_long_table(120, 1, 0)]
    _job(home, blocks, [_section(blocks)])
    _, out, doc = _run(["section", JOB, "s1", "--max-tokens", "500"], capsys)
    assert est_tokens(out) <= 500
    shown = len(doc["tables"][0]["rows"]) + 1
    assert doc["tables"][0]["rows_shown"] == f"1-{shown} of 120"
    assert doc["partial"]["lines"] == f"1-{shown} of 120"
    assert doc["next"] == f"c0.{shown}"
    assert any("--cursor" in line and "to continue this section" in line for line in doc["help"])


# --- cursors: "Following the cursors through a table" -------------------------------------------


def _follow(
    argv: list[str], capsys: pytest.CaptureFixture[str], budget: int
) -> list[tuple[str, Any]]:
    outputs: list[tuple[str, Any]] = []
    cursor: str | None = None
    for _ in range(60):
        full = [*argv, "--max-tokens", str(budget)]
        if cursor is not None:
            full += ["--cursor", cursor]
        code, out, doc = _run(full, capsys)
        assert code == 0
        outputs.append((out, doc))
        if not doc["truncated"]:
            return outputs
        cursor = doc["next"]
    raise AssertionError("cursors did not end")


def _assert_all_rows_once(outputs: list[tuple[str, Any]], table: Block, budget: int) -> None:
    data = [line.split("\t") for line in table["text"].split("\n")][1:]
    collected: list[list[str]] = []
    for out, doc in outputs:
        assert est_tokens(out) <= budget
        for entry in doc.get("tables", []):
            assert entry["id"] == table["id"]
            assert entry["rows"], "every output of the table holds data rows"
            assert list(entry["rows"][0]) == ["Name", "Qty", "Amount"]
            collected += [list(r.values()) for r in entry["rows"]]
    assert collected == data
    assert len(collected) == 39


def test_following_page_cursors_returns_the_39_data_rows_once(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    intro = make_block(1, 0, "Intro of the page", bbox=(72, 40, 360, 52))
    table = _long_table(40, 1, 1)
    _job(home, [intro, table])
    outputs = _follow(["page", JOB, "--page", "1"], capsys, 500)
    assert len(outputs) >= 2
    _assert_all_rows_once(outputs, table, 500)
    cut = [doc for _, doc in outputs if doc.get("partial")]
    assert cut and all(doc["partial"]["block"] == table["id"] for doc in cut)
    assert all("rows_shown" in e for _, doc in outputs for e in doc.get("tables", []))


def test_following_section_cursors_returns_the_39_data_rows_once(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = _long_table(40, 1, 1)
    blocks = [make_block(1, 0, "Intro of the section", bbox=(72, 40, 360, 52)), table]
    _job(home, blocks, [_section(blocks)])
    outputs = _follow(["section", JOB, "s1"], capsys, 500)
    assert len(outputs) >= 2
    _assert_all_rows_once(outputs, table, 500)


def test_page_help_continues_a_cut_table_with_the_same_command(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, [_long_table(120)])
    _, _, doc = _run(["page", JOB, "--page", "1", "--max-tokens", "500"], capsys)
    argv = doc["help"][0].split("`")[1].split()[1:]
    assert argv[-2:] == ["--max-tokens", "500"]
    code, _, more = _run(argv, capsys)
    assert code == 0
    assert more["tables"][0]["rows_shown"].startswith(f"{len(doc['tables'][0]['rows']) + 2}-")


# --- older jobs and fit_view ---------------------------------------------------------------------


def test_job_without_the_table_key_reads_as_text(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = [make_block(1, 0, "Name\tQty\nitem\t1", bbox=(72, 40, 360, 64))]
    _without_table(blocks[0])
    _job(home, blocks)
    code, doc = run_cli(["page", JOB, "--page", "1"], capsys)
    assert code == 0
    assert doc["blocks"][0]["text"] == "Name\tQty\nitem\t1"
    assert "tables" not in doc


def test_fit_view_cut_of_a_table_keeps_its_header_and_one_data_row() -> None:
    entries = [make_entry(0, _long_table(30))]

    def build(fit: Fit) -> tuple[dict[str, Any], list[str]]:
        return {"x": "y" * 4000, "tables": table_entries(fit)}, []

    fit = fit_view(entries, build, 50)
    assert fit.shown[0].last == 2
    assert fit.next == "c0.2"
