"""Repeated rows of drawn word tables, and captions that say a table goes on. Invented data only."""

from collections.abc import Sequence
from pathlib import Path

import pytest

from analyze_document_axi.contracts import Block
from analyze_document_axi.pdf.captions import caption_info
from analyze_document_axi.pdf.table_chains import link_chains
from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.table_chain import logical_rows
from helpers import Text, make_block, make_pdf, make_table_block

HEAD = [["NOMOR", "NAMA", "TINGKAT"], ["", "", "RENDAH"]]


def rows(start: int, count: int) -> list[list[str]]:
    return [[f"AC-{n}", f"Aturan {n}", "x"] for n in range(start, start + count)]


def linked(first: Sequence[Sequence[str]], second: Sequence[Sequence[str]]) -> list[Block]:
    blocks = [make_table_block(1, 0, first), make_table_block(2, 0, second)]
    assert link_chains(blocks) == 1
    return blocks


def repeated(blocks: Sequence[Block]) -> int:
    table = blocks[1]["table"]
    assert table is not None and "chain" in table
    return table["chain"]["repeated_header"]


def test_the_first_rows_again_are_a_repeated_header() -> None:
    blocks = linked([*HEAD, *rows(1, 5)], [*HEAD, *rows(6, 4)])
    assert repeated(blocks) == 2
    grid, joined, dropped = logical_rows([b["table"] for b in blocks if b["table"] is not None])
    assert (len(grid), joined, dropped) == (11, 0, 2)
    assert [r[0] for r in grid] == ["NOMOR", "", *(f"AC-{n}" for n in range(1, 10))]


def test_the_words_of_a_header_cell_may_come_in_another_order() -> None:
    first = [["NOMOR", "KONTROL PRIVASI DASAR", "TINGKAT"], HEAD[1], *rows(1, 5)]
    second = [["NOMOR", "DASAR KONTROL PRIVASI", "TINGKAT"], HEAD[1], *rows(6, 4)]
    assert repeated(linked(first, second)) == 2
    other = [["NOMOR", "TINGKAT", "KONTROL PRIVASI DASAR"], HEAD[1], *rows(6, 4)]
    assert repeated(linked(first, other)) == 0  # other columns


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ([*HEAD, *rows(1, 5)], rows(6, 4)),  # no header on the second part
        ([["Bagian", "", ""], *rows(1, 5)], [["Bagian", "", ""], *rows(6, 4)]),  # one cell only
        (rows(1, 5), rows(1, 5)),  # the whole part again is data
        (rows(1, 9), [*rows(1, 4), *rows(20, 2)]),  # more rows than a header has
    ],
)
def test_other_equal_rows_stay(first: list[list[str]], second: list[list[str]]) -> None:
    assert repeated(linked(first, second)) == 0


def test_found_header_rows_are_counted_as_before() -> None:
    blocks = [
        make_table_block(1, 0, [HEAD[0], *rows(1, 5)], header_rows=1),
        make_table_block(2, 0, [HEAD[0], *rows(6, 4)], header_rows=1),
    ]
    assert link_chains(blocks) == 1
    assert repeated(blocks) == 1


@pytest.mark.parametrize(
    ("line", "name"),
    [
        ("Table 2 (continued)", "Table 2"),
        ("Table 2 (cont.) Local tools", "Table 2"),
        ("TABLE 3-1 (Continued)", None),  # the number ends at the dash, as before
        ("Table 2 continued", "Table 2"),
        ("Continued Table 2.4.8", "Table 2.4.8"),
        ("Lanjutan Tabel 2.4.8", "Tabel 2.4.8"),
        ("Tabel 5. Daftar alat", "Tabel 5"),
        ("Table 2 continued to grow in this period", None),
        ("Table 2 shows the cont. values", None),
        ("Tabel 2 memuat daftar alat", None),
        ("Lanjutan Figure 2", None),
        ("Lanjutan 2.4.8", None),
    ],
)
def test_captions_that_go_on(line: str, name: str | None) -> None:
    info = caption_info(make_block(1, 0, line, size=10), 10.0)
    assert (info["name"] if info else None) == name
    assert info is None or info["type"] == "table"


@pytest.mark.parametrize(
    ("caption", "links"),
    [
        ("Table 3 (continued)", True),
        ("Lanjutan Tabel 3", True),
        ("Table 4 (new)", False),
        ("Tabel 4: Lainnya", False),
    ],
)
def test_the_caption_decides_the_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caption: str, links: bool
) -> None:
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(tmp_path / "store"))
    pages: list[list[Text]] = []
    for page, lead in enumerate(("Table 3: Setoran", caption)):
        runs = [Text(40, 60, lead, size=9)]
        for n in range(20):
            cells = (f"{n + 1:02d}/12/2026", f"Setoran {n}", f"{n + 1}.000,00")
            runs += [
                Text(x, 80 + 14 * n, c, size=9) for x, c in zip((40, 130, 300), cells, strict=True)
            ]
        runs += [Text(40, 500, "Penutup.", size=9)] if page else []
        pages.append(runs)
    job, _, _ = index_pdf(make_pdf(tmp_path / "a.pdf", pages, width=595, height=842))
    tables = [b["table"] for b in job.blocks() if b["table"] is not None]
    assert len(tables) == 2
    assert all(("chain" in t) == links for t in tables)
