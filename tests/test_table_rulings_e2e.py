"""Ruled tables end to end (add-table-rulings): `index`, `table`, `page`, `search`, `export`.

Invented PDFs only, drawn with `make_pdf(..., strokes=...)` or with `pymupdf` for a rotated page.
Every command runs in process through `cli.run`. Each test asserts what the reader gave (fragments,
rules, rotation) before it checks the result, so a scenario cannot pass for the wrong reason.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pymupdf
import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import EXTRACT_SCHEMA, Block, Table, est_tokens
from analyze_document_axi.pack.render import CITATION
from analyze_document_axi.pdf.blocks import form_blocks
from analyze_document_axi.pdf.reader import RawPage, read_pdf
from analyze_document_axi.pdf.rows import join_rows
from analyze_document_axi.pdf.tables import find_tables
from analyze_document_axi.store import open_job
from helpers import STATEMENT_SIZE, Stroke, Text, grid_strokes, make_pdf, statement_pages
from test_table_rulings import WORDS_RUNS, WORDS_XS, WORDS_YS, texts_of

TITLE = "Tool comparison"
PARAGRAPH = (
    "The tools above were compared on one small machine",
    "and the results were written down in plain words",
    "for anyone who wants to repeat them later.",
)
RUNS = [
    Text(60, 70, TITLE, "hebo", 12),
    *WORDS_RUNS,
    *(Text(60, 250 + 12 * i, line) for i, line in enumerate(PARAGRAPH)),
]
FRAGMENTS = 1 + 15 + 3  # the title, the 15 text lines of the grid, the paragraph lines
RULES = 9  # five horizontal and four vertical lines
WRAPPED = "Runs on a laptop without a GPU"
BUDGET = 4000

# a header row and three rows of a name and two numbers, inside a full grid of lines
MODEL_XS = [60.0, 200.0, 300.0, 400.0]
MODEL_YS = [100.0, 124.0, 148.0, 172.0, 196.0]
MODELS = (
    ("Model", "F1", "Acc"),
    ("Base", "81.2", "90.1"),
    ("Large", "88.8", "94.6"),
    ("Huge", "90.3", "95.2"),
)
MODEL_RUNS = [
    Text(x + 6, y - 8, cell, "hebo" if r == 0 else "helv")
    for r, (y, row) in enumerate(zip(MODEL_YS[1:], MODELS, strict=True))
    for x, cell in zip(MODEL_XS, row, strict=False)
]


def call(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, dict[str, Any]]:
    """Run the CLI; returns the exit code, the raw stdout and stdout decoded as TOON."""
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip()) if out.strip() else {}


def index(pdf: Path, capsys: pytest.CaptureFixture[str], *flags: str) -> dict[str, Any]:
    code, _, summary = call(["index", str(pdf), *flags], capsys)
    assert code == 0
    return summary


def words_pdf(path: Path) -> Path:
    """The ruled words table with a title above it and a paragraph below it."""
    return make_pdf(path, [RUNS], strokes=[grid_strokes(WORDS_XS, WORDS_YS)])


def models_pdf(path: Path, strokes: Sequence[Stroke]) -> Path:
    return make_pdf(path, [MODEL_RUNS], strokes=[strokes])


def reader_page(pdf: Path, fragments: int, rules: int) -> RawPage:
    page = read_pdf(pdf).pages[0]
    assert (len(page.lines), len(page.rules)) == (fragments, rules)
    return page


def tables_of(job: str) -> list[Block]:
    return [b for b in open_job(job).blocks() if b["kind"] == "table"]


def table_of(block: Block) -> Table:
    table = block["table"]
    assert table is not None
    return table


def indexed_words(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str = "words.pdf"
) -> tuple[str, Block]:
    pdf = words_pdf(tmp_path / name)
    reader_page(pdf, FRAGMENTS, RULES)
    summary = index(pdf, capsys)
    assert summary["table_blocks"] == 1
    (block,) = tables_of(str(summary["job"]))
    return str(summary["job"]), block


# ---- index ------------------------------------------------------------------------------------


def test_index_stores_the_ruled_words_table(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job, block = indexed_words(tmp_path, capsys)
    manifest = open_job(job).manifest()
    assert manifest["extract_schema"] == EXTRACT_SCHEMA
    assert manifest["counts"]["table_blocks"] == 1
    table = table_of(block)
    assert table["source"] == "rulings"
    assert (table["rows"], table["cols"], table["header_rows"]) == (4, 3, 0)
    assert texts_of(table)[1, 1] == WRAPPED


def test_text_around_the_grid_stays_in_blocks_of_its_own(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job, block = indexed_words(tmp_path, capsys)
    blocks = open_job(job).blocks()
    assert [b["kind"] for b in blocks] == ["heading", "table", "text"]
    title, _, paragraph = blocks
    assert title["text"] == TITLE and paragraph["text"] == "\n".join(PARAGRAPH)
    lines = block["text"].split("\n")
    assert len(lines) == 4
    assert lines[0] == "Tool\tStrength\tWeakness"
    assert lines[1].split("\t")[1] == WRAPPED
    assert title["bbox"][3] < block["bbox"][1] and block["bbox"][3] < paragraph["bbox"][1]
    for other in (title, paragraph):
        assert not {"Alpha", "Gamma", "Strength", "Weakness"} & set(other["text"].split())


def test_the_same_result_on_every_run(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = words_pdf(tmp_path / "words.pdf")
    reader_page(pdf, FRAGMENTS, RULES)
    job = str(index(pdf, capsys)["job"])
    before = open_job(job).blocks()
    again = index(pdf, capsys, "--force")
    assert again["reused"] is False and again["job"] == job
    after = open_job(job).blocks()
    assert len(before) == len(after) == 3
    assert [b["id"] for b in before] == [b["id"] for b in after]
    assert [b["text"] for b in before] == [b["text"] for b in after]
    assert [b["table"] for b in before] == [b["table"] for b in after]
    assert [b["bbox"] for b in before] == [b["bbox"] for b in after]


def test_a_rotated_page_gives_no_table(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=432, height=648)
    for run in RUNS:
        page.insert_text((run.x, run.y), run.text, fontname=run.font, fontsize=run.size)
    for x0, y0, x1, y1 in grid_strokes(WORDS_XS, WORDS_YS):
        page.draw_line((x0, y0), (x1, y1), width=0.5)
    page.set_rotation(90)
    pdf = tmp_path / "rotated.pdf"
    pdf.write_bytes(doc.tobytes(no_new_id=True))
    doc.close()
    raw = read_pdf(pdf).pages[0]
    assert raw.rotation == 90 and raw.rules == [] and len(raw.lines) == FRAGMENTS
    summary = index(pdf, capsys)
    assert summary["table_blocks"] == 0
    blocks = open_job(str(summary["job"])).blocks()
    assert blocks and all(b["kind"] != "table" for b in blocks)
    assert any("Alpha" in b["text"] for b in blocks)  # the text is kept as text


# ---- drawn lines only add tables --------------------------------------------------------------


def test_a_ruled_numbers_table_equals_the_same_table_without_lines(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    plain = models_pdf(tmp_path / "plain.pdf", ())
    ruled = models_pdf(tmp_path / "ruled.pdf", grid_strokes(MODEL_XS, MODEL_YS))
    assert reader_page(plain, 12, 0).lines == reader_page(ruled, 12, 9).lines
    (without,) = tables_of(str(index(plain, capsys)["job"]))
    (with_lines,) = tables_of(str(index(ruled, capsys)["job"]))
    a, b = table_of(without), table_of(with_lines)
    assert (a["rows"], a["cols"], a["header_rows"]) == (4, 3, 1)
    assert a["columns"] == ["Model", "F1", "Acc"]
    assert (b["rows"], b["cols"], b["header_rows"], b["columns"]) == (4, 3, 1, a["columns"])
    assert b["cells"] == a["cells"]
    assert b == a
    assert (a["source"], b["source"]) == ("geometry", "geometry")
    assert with_lines["text"] == without["text"]


def test_a_pdf_without_lines_gives_the_blocks_of_the_text_layer_rule_alone(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = make_pdf(
        tmp_path / "statement.pdf",
        statement_pages(),
        width=STATEMENT_SIZE[0],
        height=STATEMENT_SIZE[1],
    )
    content = read_pdf(pdf)
    assert all(raw.rules == [] and raw.lines for raw in content.pages)
    job = str(index(pdf, capsys)["job"])
    stored = open_job(job).blocks()
    sha = open_job(job).manifest()["source"]["sha256"]
    expected: list[Block] = []
    for raw in content.pages:  # the text-layer rule alone: `find_tables` called without rules
        lines, tables = find_tables(raw.lines, raw.width, raw.height)
        expected += form_blocks(raw.page, join_rows(lines, raw.width), sha, tables)
    # headings are marked later, so a text block may be stored as a heading
    assert [(b["id"], b["kind"] == "table", b["text"], b["table"]) for b in stored] == [
        (b["id"], b["kind"] == "table", b["text"], b["table"]) for b in expected
    ]
    sizes = [
        (table_of(b)["rows"], table_of(b)["cols"], table_of(b)["source"])
        for b in stored
        if b["table"]
    ]
    assert sizes == [(9, 5, "geometry"), (6, 5, "geometry")]


# ---- a table block records how it was found ---------------------------------------------------


def test_the_ruled_table_records_its_source_and_the_line_positions(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, block = indexed_words(tmp_path, capsys)
    table = table_of(block)
    assert table["source"] == "rulings"
    assert table["col_x"] == [[60.0, 160.0], [160.0, 290.0], [290.0, 400.0]]


def test_the_results_table_records_the_text_layer_as_its_source(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = models_pdf(tmp_path / "plain.pdf", ())
    reader_page(pdf, 12, 0)
    (block,) = tables_of(str(index(pdf, capsys)["job"]))
    assert table_of(block)["source"] == "geometry"


# ---- the lookups ------------------------------------------------------------------------------


def _within_budget(out: str) -> None:
    assert est_tokens(out) <= BUDGET


def test_table_lists_the_ruled_table_and_gives_its_cells(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job, block = indexed_words(tmp_path, capsys)
    code, out, listing = call(["table", job], capsys)
    assert code == 0
    _within_budget(out)
    (entry,) = listing["tables"]
    assert (entry["id"], entry["page"], entry["rows"], entry["cols"]) == (block["id"], 1, 4, 3)
    assert str(entry["columns"]) == "c1 | c2 | c3"

    code, out, doc = call(["table", job, block["id"]], capsys)
    assert code == 0 and doc["truncated"] is False
    _within_budget(out)
    assert (doc["size"], doc["header_rows"]) == ("4x3", 0)
    assert list(doc["columns"]) == ["c1", "c2", "c3"]
    cells = doc["cells"]
    assert len(cells) == 12
    assert [(c["row"], c["col"]) for c in cells] == [
        (r, c) for r in range(1, 5) for c in range(1, 4)
    ]
    assert all(c["span"] == 1 for c in cells)
    wrapped = next(c for c in cells if (c["row"], c["col"]) == (2, 2))
    assert wrapped["text"] == WRAPPED


def test_page_shows_the_pointer_row_and_the_rows_by_column_name(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job, block = indexed_words(tmp_path, capsys)
    code, out, page = call(["page", job, "--page", "1"], capsys)
    assert code == 0 and page["truncated"] is False
    _within_budget(out)
    assert [b["kind"] for b in page["blocks"]] == ["heading", "table", "text"]
    pointer = page["blocks"][1]
    assert pointer["id"] == block["id"] and pointer["text"] == "table 4x3, see tables"
    (entry,) = page["tables"]
    assert entry["id"] == block["id"]
    assert (entry["size"], entry["header_rows"], entry["rows_shown"]) == ("4x3", 0, "1-4 of 4")
    rows = entry["rows"]
    assert len(rows) == 4 and all(list(row) == ["c1", "c2", "c3"] for row in rows)
    assert rows[1] == {
        "c1": "Alpha",
        "c2": WRAPPED,
        "c3": "Slow on large inputs and needs a lot of memory",
    }


def test_search_finds_the_wrapped_cell(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job, block = indexed_words(tmp_path, capsys)
    code, out, doc = call(["search", job, "laptop"], capsys)
    assert code == 0
    _within_budget(out)
    (hit,) = doc["hits"]
    assert (hit["id"], hit["kind"], hit["page"], hit["cell"]) == (block["id"], "table", 1, "r2c2")
    assert doc["matches"]["table"] == 1


def test_export_cites_the_table_block(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job, block = indexed_words(tmp_path, capsys)
    out_dir = tmp_path / "pack"
    code, out, doc = call(["export", job, "--out", str(out_dir)], capsys)
    assert code == 0 and doc["tables"] == 1 and doc["blocks"] == doc["citations"] == 3
    _within_budget(out)
    parts = sorted((out_dir / "parts").glob("*.md"))
    assert len(parts) == 1
    text = parts[0].read_text("utf-8")
    cited = [m[2] for m in CITATION.finditer(text) if m[3] is None]
    assert cited.count(block["id"]) == 1 and len(cited) == 3
    assert f"[p1 {block['id']}] table 4x3, 0 header rows" in text
    assert "| r1 | Tool | Strength | Weakness |" in text
    assert f"| r2 | Alpha | {WRAPPED} |" in text
