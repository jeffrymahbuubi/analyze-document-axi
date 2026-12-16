"""Tables over page breaks end to end (link-tables-across-pages U5): drawn PDFs, real commands.

Invented documents only, run in process through `cli.run`. A text-layer statement (no drawn lines,
right-aligned amounts, an account column, a running head and a page number on each page) runs over
two or three pages; a ruled table has a cut row and a 2-row remainder at a break. Text-layer
tables over pages are in no real document of the eval set: these PDFs are their only test.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import csv
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pymupdf
import pytest
import toon_format

from analyze_document_axi import cli, contracts
from analyze_document_axi.contracts import Block, Table, TableChain
from analyze_document_axi.store import open_job
from helpers import Stroke, Text, make_pdf, statement_pages

XS = (40.0, 104.0, 330.0, 540.0)  # date, description, account (left edges), amount (right edge)
HEAD = ("Tanggal", "Keterangan", "No. Rekening Tujuan", "Jumlah")
WORDS = ("Gaji", "Listrik", "Setoran tunai", "Pulsa", "Bunga", "Biaya admin", "Tarik tunai")
LONG = "Transfer ke rekening tabungan keluarga"  # a description wider than the others
LONE = "7788990011"  # an account number that stands on the second part only
LONE_ROW = 50  # its row index in the document's rows
RUNNING_HEAD = "Rekening Koran Tabungan Contoh"
BUDGET = 500


def call(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, dict[str, Any]]:
    """Run the CLI; returns the exit code, the raw stdout and stdout decoded as TOON."""
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip()) if out.strip() else {}


def index(pdf: Path, capsys: pytest.CaptureFixture[str], *flags: str) -> str:
    code, _, summary = call(["index", str(pdf), *flags], capsys)
    assert code == 0
    return str(summary["job"])


def tab(block: Block) -> Table:
    table = block["table"]
    assert table is not None
    return table


def chain_of(block: Block) -> TableChain:
    chain = tab(block).get("chain")
    assert chain is not None
    return chain


def tables_of(job: str) -> list[Block]:
    return [b for b in open_job(job).blocks() if b["kind"] == "table"]


def stored_cells(*blocks: Block) -> list[tuple[int, int, int, str]]:
    """`(part, row, col, text)` of every stored cell, rows and columns 1-based, sorted."""
    return sorted(
        (part, c["row"] + 1, c["col"] + 1, c["text"])
        for part, block in enumerate(blocks, 1)
        for c in tab(block)["cells"]
    )


def records_of(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.reader(handle))


# ---- a text-layer statement: no lines, running head and page number on every page -------------


def row_cells(i: int, page: int) -> tuple[str, str, str, str]:
    """Row `i` of the statement as printed on `page`: amounts grow wider with the page."""
    account = LONE if (i, page) == (LONE_ROW, 3) else f"55{page}{i:07d}"
    amount = f"{(i * 7919 + 13) % 10 ** (page + 3):,}".replace(",", ".") + ",00"
    pool = WORDS if page == 3 else (*WORDS, LONG)  # page 3 holds no wide description
    return (f"{1 + (i * 7) % 28:02d}/12/2026", pool[(i + page) % len(pool)], account, amount)


def row_runs(y: float, cells: Sequence[str], bold: bool = False) -> list[Text]:
    font = "hebo" if bold else "helv"
    width = pymupdf.get_text_length(cells[3], fontname=font, fontsize=8)
    xs = (XS[0], XS[1], XS[2], XS[3] - width)
    return [Text(x, y, cell, font, 8) for x, cell in zip(xs, cells, strict=True)]


def furniture(page: int, pages: int) -> list[Text]:
    return [
        Text(40, 30, RUNNING_HEAD, size=8),
        Text(40, 815, f"Halaman {page} dari {pages}", size=8),
    ]


def statement_pdf(
    path: Path,
    rows: Sequence[int] = (46, 44),
    *,
    header: Sequence[Sequence[str] | None] = (HEAD, None),
    lead: Sequence[Text] = (),
    first_lead: Sequence[Text] = (),
    trail: Sequence[Text] = (),
) -> Path:
    """A cover page, one page per entry of `rows`, and a closing page (three pages or more, so
    the running head and page number are marked as furniture). `header[k]` is the bold header row
    printed above the rows of table page k (None: no header); `lead` is text above the table of
    every page after the first table page, `first_lead` above the first, `trail` text below the
    rows of the first table page."""
    total = len(rows) + 2
    cover = [*furniture(1, total), Text(40, 120, "Ringkasan Rekening", "hebo", 12)]
    pages = [cover]
    start = 0
    for k, count in enumerate(rows):
        page = k + 2
        runs = furniture(page, total) + list(first_lead if k == 0 else lead)
        y = 118.0
        if (header_row := header[k]) is not None:
            runs += row_runs(y, header_row, True)
            y += 13
        for i in range(count):
            runs += row_runs(y, row_cells(start + i, page))
            y += 13
        if k == 0:
            runs += list(trail)
        pages.append(runs)
        start += count
    pages.append(
        [*furniture(total, total), Text(40, 120, "Catatan penutup untuk pengujian.", size=9)]
    )
    return make_pdf(path, pages, width=595, height=842)


# ---- a ruled table, and a remainder at the foot of a page --------------------------------------

XR = [60.0, 220.0, 400.0, 540.0]


def cells_at(y: float, row: Sequence[str], bold: bool = False) -> list[Text]:
    return [
        Text(x + 6, y, t, "hebo" if bold else "helv", 8) for x, t in zip(XR, row, strict=False) if t
    ]


def across(y: float) -> Stroke:
    return (XR[0], y, XR[-1], y)


def down(y0: float, y1: float) -> list[Stroke]:
    return [(x, y0, x, y1) for x in XR]


def four_pages(
    path: Path,
    two: list[Text],
    three: list[Text],
    lines_two: list[Stroke],
    lines_three: list[Stroke],
) -> Path:
    """A cover, the two table pages with their drawn lines, and a closing page."""
    pages = [
        [*furniture(1, 4), Text(40, 120, "Perbandingan Alat", "hebo", 12)],
        [*furniture(2, 4), *two],
        [*furniture(3, 4), *three],
        [*furniture(4, 4), Text(40, 120, "Catatan penutup.", size=9)],
    ]
    return make_pdf(path, pages, strokes=[[], lines_two, lines_three, []], width=595, height=842)


def ruled_pdf(path: Path, *, cut: bool = True) -> Path:
    """A ruled table over pages 2 and 3. With `cut` a cell of the last row goes on in page 3 (the
    vertical lines run on to the foot and start at the top); without it lines close the grid."""
    two = cells_at(124, ("Alat", "Kekuatan", "Kelemahan"), True)
    for k in range(16):  # the last row is the cut one
        y = 134 + 36 * k
        two += cells_at(y + 12, (f"Alat {k + 1}", "Tahan lama dan", "Mahal"))
        two += cells_at(y + 24, ("", "mudah dipasang", ""))
    lines = [across(110)] + [across(134 + 36 * k) for k in range(16)]
    three = cells_at(118, ("", "di ruang terbuka", "") if cut else ("Alat 17", "Ringan", "Rapuh"))
    for k in range(1, 8):
        three += cells_at(130 + 36 * k - 24, (f"Alat {17 + k}", "Ringan", "Rapuh"))
    below = [across(130 + 36 * k) for k in range(8)]
    if cut:
        return four_pages(path, two, three, [*lines, *down(110, 790)], [*below, *down(100, 382)])
    closed = [*lines, across(710), *down(110, 710)]
    return four_pages(path, two, three, closed, [across(100), *below, *down(100, 382)])


def remainder_pdf(path: Path, *, follows: bool = True) -> Path:
    """A header and one wrapped row at the foot of page 2 (lines run on below the text); with
    `follows`, page 3 starts with the rest of that row and two more rows in the same columns."""
    two = [Text(60, 130, "Alat berikut dibandingkan pada satu mesin kecil.", size=9)]
    two += cells_at(692, ("Alat", "Kekuatan", "Kelemahan"), True)
    two += cells_at(722, ("Alpha", "Jalan di laptop", "Lambat"))
    two += cells_at(734, ("", "tanpa GPU dan", "")) + cells_at(746, ("", "tanpa jaringan", ""))
    lines_two = [across(676), across(702), *down(676, 790)]
    if not follows:
        return four_pages(path, two, [], lines_two, [])
    three = cells_at(118, ("", "dan tanpa proxy", ""))
    three += cells_at(154, ("Gamma", "Murah", "Rapuh"))
    three += cells_at(190, ("Delta", "Ringan", "Mahal"))
    return four_pages(path, two, three, lines_two, [across(136), across(172), *down(100, 208)])


# ---- text-layer chains -------------------------------------------------------------------------


def test_a_statement_over_two_pages_is_linked(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(statement_pdf(tmp_path / "s.pdf"), capsys)
    first, second = tables_of(job)
    assert (first["page"], second["page"]) == (2, 3)
    assert (tab(first)["rows"], tab(second)["rows"]) == (47, 44)  # header + 46, 44
    code, _, listing = call(["table", job], capsys)
    assert code == 0 and [t["part"] for t in listing["tables"]] == ["1/2", "2/2"]
    assert listing["tables"][1]["columns"] == " | ".join(HEAD)  # the names of the first part
    code, _, one = call(["table", job, second["id"]], capsys)
    assert (one["part"], one["head"], one["before"]) == ("2 of 2", first["id"], first["id"])
    assert "after" not in one and "split_row" not in one and one["header_rows"] == 0
    assert any("--chain" in line for line in one["help"])


def test_the_chain_view_holds_every_row_of_both_parts_once(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(statement_pdf(tmp_path / "s.pdf"), capsys)
    first, second = tables_of(job)
    code, _, chain = call(["table", job, second["id"], "--chain", "--max-tokens", "20000"], capsys)
    assert code == 0 and chain["table"] == first["id"] and chain["pages"] == "2-3"
    assert chain["size"] == "91x4" and chain["truncated"] is False
    assert chain["columns"] == list(HEAD)
    assert [(p["part"], p["id"], p["page"], p["rows"]) for p in chain["parts"]] == [
        (1, first["id"], 2, 47),
        (2, second["id"], 3, 44),
    ]
    stored = stored_cells(first, second)
    shown = sorted((c["part"], c["row"], c["col"], c["text"]) for c in chain["cells"])
    assert shown == stored and chain["count"] == "91 of 91 total"


def test_a_repeated_header_row_stays_a_row_and_leaves_the_csv(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = statement_pdf(tmp_path / "s.pdf", header=(HEAD, HEAD))
    job = index(pdf, capsys)
    first, second = tables_of(job)
    assert chain_of(second)["repeated_header"] == 1
    assert tab(second)["header_rows"] == 1 and tab(second)["rows"] == 45
    assert second["text"].split("\n")[0].split("\t") == list(HEAD)
    _, _, chain = call(["table", job, first["id"], "--chain", "--max-tokens", "20000"], capsys)
    assert [p["header_rows"] for p in chain["parts"]] == [1, 1] and chain["size"] == "92x4"
    target = tmp_path / "t.csv"
    code, _, out = call(["table", job, second["id"], "--csv", str(target), "--chain"], capsys)
    assert code == 0 and out["parts"] == 2 and out["dropped_header_rows"] == 1
    assert out["joined_rows"] == 0 and out["records"] == 91
    records = records_of(target)
    assert records[0] == list(HEAD) and records.count(list(HEAD)) == 1
    assert records[47] == list(row_cells(46, 3))  # the first data row of page 3 follows row 46


def test_the_csv_of_a_chain_is_the_csv_of_each_part_in_order(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(statement_pdf(tmp_path / "s.pdf"), capsys)
    first, second = tables_of(job)
    whole, one = tmp_path / "w.csv", tmp_path / "p.csv"
    _, _, out = call(["table", job, first["id"], "--csv", str(whole), "--chain"], capsys)
    assert out["records"] == 91 and out["fields"] == 91 * 4 and out["dropped_header_rows"] == 0
    _, _, only = call(["table", job, second["id"], "--csv", str(one)], capsys)
    assert only["records"] == 44 and "parts" not in only
    assert records_of(whole)[47:] == records_of(one)


def test_the_cursors_of_the_chain_view_return_every_cell_once(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(statement_pdf(tmp_path / "s.pdf"), capsys)
    first, second = tables_of(job)
    argv = ["table", job, first["id"], "--chain", "--max-tokens", str(BUDGET)]
    shown: list[tuple[int, int, int, str]] = []
    calls = 0
    while calls < 100:  # a bound, never reached
        calls += 1
        code, out, data = call(argv, capsys)
        assert code == 0 and contracts.est_tokens(out) <= BUDGET
        shown += [(c["part"], c["row"], c["col"], c["text"]) for c in data["cells"]]
        if not data["truncated"]:
            break
        argv = ["table", job, first["id"], "--chain", "--max-tokens", str(BUDGET)]
        argv += ["--cursor", str(data["next"])]
    stored = stored_cells(first, second)
    assert calls > 3 and sorted(shown) == stored


def test_three_parts_with_other_widths_make_one_chain(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = statement_pdf(tmp_path / "s.pdf", (46, 52, 12), header=(HEAD, None, None))
    job = index(pdf, capsys)
    blocks = tables_of(job)
    assert [b["page"] for b in blocks] == [2, 3, 4]
    extents = [str(tab(b)["col_x"]) for b in blocks]
    assert len(set(extents)) == 3  # the text extents of the columns differ on each page
    assert [chain_of(b)["part"] for b in blocks] == [1, 2, 3]
    _, _, chain = call(["table", job, blocks[2]["id"], "--chain", "--max-tokens", "20000"], capsys)
    assert chain["pages"] == "2-4" and chain["size"] == "111x4" and len(chain["parts"]) == 3


def test_page_search_and_export_name_the_part(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(statement_pdf(tmp_path / "s.pdf"), capsys)
    first, second = tables_of(job)
    _, _, page = call(["page", job, "--page", "3"], capsys)
    (entry,) = page["tables"]
    keys = list(entry)
    assert (entry["part"], entry["head"]) == ("2 of 2", first["id"])
    assert keys[keys.index("rows_shown") + 1 : keys.index("rows")] == ["part", "head"]
    _, _, other = call(["page", job, "--page", "2"], capsys)
    assert other["tables"][0]["part"] == "1 of 2" and other["tables"][0]["head"] == first["id"]
    code, _, hits = call(["search", job, LONE], capsys)
    assert code == 0 and hits["hits"][0]["page"] == 3
    assert hits["hits"][0]["id"] == second["id"] and hits["hits"][0]["cell"].startswith("r")
    out = tmp_path / "pack"
    assert call(["export", job, "--out", str(out)], capsys)[0] == 0
    text = "\n".join(p.read_text(encoding="utf-8") for p in sorted(out.rglob("*.md")))
    assert "table 47x4, 1 header row; part 1 of 2\n" in text
    assert f"table 44x4, 0 header rows; part 2 of 2 of table {first['id']}" in text
    assert text.count(LONE) >= 1


# ---- what must not link ------------------------------------------------------------------------

ABOVE = (Text(40, 100, "Rincian lanjutan", "hebo", 11),)
BELOW = (Text(40, 770, "Saldo akhir dihitung setelah semua transaksi diproses.", size=9),)
OTHER_HEAD = ("Tgl", "Uraian", "Rekening", "Saldo")
NOT_LINKED: dict[str, dict[str, Any]] = {
    "heading between": {"lead": ABOVE},
    "paragraph after the first part": {"trail": BELOW},
    "other header text": {"header": (HEAD, OTHER_HEAD)},
}


@pytest.mark.parametrize("name", NOT_LINKED)
def test_tables_that_only_follow_each_other_stay_apart(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    job = index(statement_pdf(tmp_path / "s.pdf", **NOT_LINKED[name]), capsys)
    blocks = tables_of(job)
    assert [b["page"] for b in blocks] == [2, 3]
    assert all("chain" not in tab(b) for b in blocks)
    assert tab(blocks[1])["header_rows"] == (1 if name == "other header text" else 0)
    _, _, listing = call(["table", job], capsys)
    assert all("part" not in row for row in listing["tables"])
    _, _, one = call(["table", job, blocks[1]["id"]], capsys)
    assert not {"part", "head", "before", "after", "split_row"} & set(one)


def test_two_different_tables_on_facing_pages_stay_apart(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(make_pdf(tmp_path / "two.pdf", statement_pages(), width=595), capsys)
    blocks = tables_of(job)
    assert [(b["page"], tab(b)["cols"]) for b in blocks] == [(1, 5), (2, 5)]
    assert all("chain" not in tab(b) for b in blocks)


@pytest.mark.parametrize(
    ("second", "linked"), [("Table 4: Other transfers", False), ("Table 3 (continued)", True)]
)
def test_a_caption_above_the_later_part_decides_the_link(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], second: str, linked: bool
) -> None:
    """`Table 3: ...` above the first part; a new number stops the link, `(continued)` keeps it."""
    first_lead = (Text(40, 104, "Table 3: Transfers in December", size=9),)
    pdf = statement_pdf(
        tmp_path / "s.pdf", first_lead=first_lead, lead=(Text(40, 104, second, size=9),)
    )
    job = index(pdf, capsys)
    assert [b["kind"] for b in open_job(job).blocks()].count("caption") == 2
    blocks = tables_of(job)
    assert [b["page"] for b in blocks] == [2, 3]
    assert [tab(b).get("chain") is not None for b in blocks] == [linked, linked]


# ---- ruled tables ------------------------------------------------------------------------------


def test_a_ruled_table_with_a_cut_row_joins_the_halves_in_the_csv(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(ruled_pdf(tmp_path / "r.pdf"), capsys)
    first, second = tables_of(job)
    assert tab(first)["source"] == "rulings" and tab(first).get("open") == ["bottom"]
    assert tab(second).get("open") == ["top"] and chain_of(second)["split_row"] is True
    assert "di ruang terbuka" in second["text"] and "di ruang terbuka" not in first["text"]
    _, _, one = call(["table", job, second["id"]], capsys)
    assert one["split_row"] is True and one["part"] == "2 of 2"
    _, _, chain = call(["table", job, first["id"], "--chain", "--max-tokens", "20000"], capsys)
    assert [p["split_row"] for p in chain["parts"]] == [False, True]
    target = tmp_path / "t.csv"
    _, _, out = call(["table", job, first["id"], "--csv", str(target), "--chain"], capsys)
    assert (
        out["joined_rows"] == 1 and out["records"] == tab(first)["rows"] + tab(second)["rows"] - 1
    )
    joined = records_of(target)[tab(first)["rows"] - 1]
    assert joined == ["Alat 16", "Tahan lama dan mudah dipasang di ruang terbuka", "Mahal"]
    call(["export", job, "--out", str(tmp_path / "pack")], capsys)
    md = "\n".join(p.read_text(encoding="utf-8") for p in (tmp_path / "pack").rglob("*.md"))
    assert "r1 continues the last row of the part before" in md


def test_a_break_between_two_rows_links_without_a_cut_row(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(ruled_pdf(tmp_path / "r.pdf", cut=False), capsys)
    first, second = tables_of(job)
    assert "open" not in tab(first) and "open" not in tab(second)
    assert chain_of(second)["part"] == 2 and chain_of(second)["split_row"] is False
    target = tmp_path / "t.csv"
    _, _, out = call(["table", job, first["id"], "--csv", str(target), "--chain"], capsys)
    rows = tab(first)["rows"] + tab(second)["rows"]
    assert out["joined_rows"] == 0 and len(records_of(target)) == rows


def test_a_two_row_remainder_at_the_foot_is_a_table_of_the_chain(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(remainder_pdf(tmp_path / "m.pdf"), capsys)
    first, second = tables_of(job)
    assert (first["page"], tab(first)["rows"], tab(first)["cols"]) == (2, 2, 3)
    assert chain_of(first)["part"] == 1 and chain_of(second)["part"] == 2
    assert chain_of(second)["split_row"] is True
    target = tmp_path / "t.csv"
    call(["table", job, first["id"], "--csv", str(target), "--chain"], capsys)
    assert (
        records_of(target)[1][1] == "Jalan di laptop tanpa GPU dan tanpa jaringan dan tanpa proxy"
    )
    alone = index(remainder_pdf(tmp_path / "a.pdf", follows=False), capsys)
    assert tables_of(alone) == []  # the same grid with no grid after it is no table


# ---- redaction and ids -------------------------------------------------------------------------


def test_an_account_on_the_second_part_is_redacted_everywhere(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(statement_pdf(tmp_path / "s.pdf"), capsys)
    out_pdf = tmp_path / "out.pdf"
    code, _, red = call(["redact", job, "--pdf-out", str(out_pdf)], capsys)
    assert code == 0 and red["entities"] == 90  # the 46 and 44 account numbers, one value each
    assert red["pdf"]["verify"] == (
        "0 of 90 values found in the text layer, metadata and objects of the file"
    )
    redacted = str(red["redacted_job"])
    source, after = tables_of(job), tables_of(redacted)
    assert [chain_of(b) for b in after] == [chain_of(b) for b in source]
    kept = row_cells(LONE_ROW, 3)[3]
    cells = {(c["row"], c["col"]): c["text"] for c in tab(after[1])["cells"]}
    assert cells[(LONE_ROW - 46, 2)].startswith("<ACCOUNT_") and cells[(LONE_ROW - 46, 3)] == kept
    texts = [
        call(["table", redacted, after[1]["id"]], capsys)[1],
        call(["table", redacted, after[0]["id"], "--chain", "--max-tokens", "20000"], capsys)[1],
        call(["page", redacted, "--page", "3"], capsys)[1],
    ]
    assert LONE not in "".join(texts) and kept in texts[1]
    assert "hits" not in call(["search", redacted, LONE], capsys)[2]
    csv_file = tmp_path / "t.csv"
    call(["table", redacted, after[0]["id"], "--csv", str(csv_file), "--chain"], capsys)
    assert LONE not in csv_file.read_text(encoding="utf-8") and len(records_of(csv_file)) == 91
    pack = tmp_path / "pack"
    assert call(["export", redacted, "--out", str(pack)], capsys)[0] == 0
    assert all(LONE not in p.read_text(encoding="utf-8") for p in pack.rglob("*") if p.is_file())
    with pymupdf.open(out_pdf) as doc:
        assert LONE not in "\n".join(str(p.get_text()) for p in doc)
        assert kept in str(doc[2].get_text())


def test_block_ids_do_not_depend_on_the_extraction_schema(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf = statement_pdf(tmp_path / "s.pdf")
    job = index(pdf, capsys)
    before = [(b["id"], b["page"], b["kind"]) for b in open_job(job).blocks()]
    patched = contracts.EXTRACT_SCHEMA + 91
    monkeypatch.setattr(contracts, "EXTRACT_SCHEMA", patched)
    monkeypatch.setattr("analyze_document_axi.pipeline.EXTRACT_SCHEMA", patched)
    assert index(pdf, capsys, "--force") == job
    assert open_job(job).manifest()["extract_schema"] == patched
    assert [(b["id"], b["page"], b["kind"]) for b in open_job(job).blocks()] == before
