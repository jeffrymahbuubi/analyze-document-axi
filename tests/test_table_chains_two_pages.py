"""Rule K in a document of two pages, where no running head or page number is marked as furniture.

A line that stands at the same height on both pages, with the same text but for its digits, may
stand between two parts. Invented data only; the last two tests index drawn PDFs.
"""

from pathlib import Path

import pytest

from analyze_document_axi.contracts import Block
from analyze_document_axi.pdf.table_chains import TWIN_TOLERANCE, link_chains
from analyze_document_axi.pipeline import index_pdf
from helpers import Text, make_block, make_pdf, make_table_block

ROWS = [[f"{n:02d}/05", f"Transfer {n}", f"{n * 1000}"] for n in range(1, 9)]


SAME_HEAD = ("Rekening Koran", "Rekening Koran")


def line(page: int, order: int, text: str, y: float) -> Block:
    return make_block(page, order, text, bbox=(40.0, y, 200.0, y + 10))


def two_pages(foot: tuple[str, str], head: tuple[str, str], *, shift: float = 0.0) -> list[Block]:
    return [
        line(1, 0, head[0], 30),
        make_table_block(1, 1, ROWS),
        line(1, 2, foot[0], 800),
        line(2, 0, head[1], 30 + shift),
        make_table_block(2, 1, ROWS),
        line(2, 2, foot[1], 800 + shift),
    ]


def test_head_and_page_number_of_a_two_page_document_may_stand_between() -> None:
    blocks = two_pages(("Halaman 1 dari 2", "Halaman 2 dari 2"), SAME_HEAD)
    assert link_chains(blocks) == 1
    assert all(b["furniture"] is None for b in blocks)  # the link marks nothing


@pytest.mark.parametrize(
    ("foot", "head"),
    [
        (("Saldo akhir bulan ini", "Halaman 2"), SAME_HEAD),
        (("Halaman 1", "Halaman 2"), ("Rekening Koran", "Daftar Kepemilikan")),
    ],
)
def test_a_line_on_one_page_only_stops_the_link(
    foot: tuple[str, str], head: tuple[str, str]
) -> None:
    assert link_chains(two_pages(foot, head)) == 0


def test_the_same_line_at_another_height_stops_the_link() -> None:
    pair = ("Halaman 1", "Halaman 2"), SAME_HEAD
    assert link_chains(two_pages(*pair, shift=TWIN_TOLERANCE)) == 1
    assert link_chains(two_pages(*pair, shift=TWIN_TOLERANCE + 1)) == 0


def statement(path: Path, *, between: bool = False) -> Path:
    pages: list[list[Text]] = []
    for page, (first, count) in enumerate(((1, 45), (46, 20)), start=1):
        runs = [
            Text(40, 30, "Rekening Koran Tabungan Contoh", size=8),
            Text(40, 815, f"Halaman {page} dari 2", size=8),
        ]
        if page == 2 and between:
            runs.append(Text(40, 80, "Daftar transaksi kartu kredit", "hebo", 12))
        y = 118.0
        if page == 1:
            cells = ("Tanggal", "Keterangan", "No. Rekening", "Jumlah")
            runs += [
                Text(x, y, c, "hebo", 8) for x, c in zip((40, 110, 300, 460), cells, strict=True)
            ]
            y += 13
        for n in range(first, first + count):
            cells = (f"{n % 28 + 1:02d}/12/2026", f"Setoran {n}", f"55{n:08d}", f"{n}.000,00")
            runs += [Text(x, y, c, size=8) for x, c in zip((40, 110, 300, 460), cells, strict=True)]
            y += 13
        pages.append(runs)
    return make_pdf(path, pages, width=595, height=842)


@pytest.mark.parametrize(("between", "parts"), [(False, 2), (True, None)])
def test_a_drawn_statement_of_two_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, between: bool, parts: int | None
) -> None:
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(tmp_path / "store"))
    job, _, _ = index_pdf(statement(tmp_path / "statement.pdf", between=between))
    tables = [b["table"] for b in job.blocks() if b["table"] is not None]
    assert len(tables) == 2
    found = [t.get("chain") for t in tables]
    assert [c and c["parts"] for c in found] == [parts, parts]
    if parts:  # the second page has the names that the redaction column rule reads
        assert tables[1]["columns"] == ["Tanggal", "Keterangan", "No. Rekening", "Jumlah"]
