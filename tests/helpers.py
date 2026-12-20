"""Test builders: synthetic PDFs, blocks and finished jobs. No real documents, no network."""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import pymupdf
import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi._version import __version__
from analyze_document_axi.contracts import (
    EXTRACT_SCHEMA,
    SCHEMA,
    Block,
    BlockKind,
    CaptionInfo,
    FigureInfo,
    FontInfo,
    Furniture,
    Graphics,
    Manifest,
    PageRecord,
    ReferenceStart,
    Section,
    Table,
    TocSource,
    block_id,
    write_json,
)
from analyze_document_axi.store import Job

_PDF_SHA = "0" * 64


@dataclass(frozen=True)
class Text:
    """One run of text on a page; `y` is the baseline measured from the top of the page."""

    x: float
    y: float
    text: str
    font: str = "helv"  # base-14 names: helv, hebo (bold), cour (mono)
    size: float = 10


def raised(
    x: float,
    y: float,
    text: str,
    mark: str,
    *,
    after: str = "",
    size: float = 10.0,
    font: str = "helv",
) -> list[Text]:
    """`text`, a raised `mark` right after it and optional text after the mark, on one line."""
    end = x + pymupdf.get_text_length(text, fontname=font, fontsize=size)
    small = round(size * 0.7, 1)
    runs = [Text(x, y, text, font, size), Text(end + 0.3, y - size * 0.35, mark, font, small)]
    if after:
        width = pymupdf.get_text_length(mark, fontname=font, fontsize=small)
        runs.append(Text(end + 0.6 + width, y, after, font, size))
    return runs


def note_line(
    x: float, y: float, mark: str, text: str, *, size: float = 8.0, font: str = "helv"
) -> list[Text]:
    """The first line of a footnote: a raised `mark`, then `text`."""
    small = round(size * 0.75, 1)
    width = pymupdf.get_text_length(mark, fontname=font, fontsize=small)
    return [Text(x, y - size * 0.3, mark, font, small), Text(x + width + 0.3, y, text, font, size)]


Stroke = tuple[float, float, float, float]  # x0, y0, x1, y1 of a drawn line


def grid_strokes(xs: Sequence[float], ys: Sequence[float]) -> list[Stroke]:
    """The lines of a full grid: one horizontal line per `ys`, one vertical line per `xs`."""
    across = [(xs[0], y, xs[-1], y) for y in ys]
    down = [(x, ys[0], x, ys[-1]) for x in xs]
    return across + down


@dataclass(frozen=True)
class Picture:
    """An embedded image; two shades are two image contents."""

    x0: float
    y0: float
    x1: float
    y1: float
    shade: int = 128


Shape = tuple[float, float, float, float]  # x0, y0, x1, y1 of a stroked, filled rectangle


def make_pdf(
    path: Path,
    pages: Sequence[Sequence[Text]],
    *,
    toc: Sequence[tuple[int, str, int]] = (),
    labels: Sequence[dict[str, Any]] = (),
    width: float = 432,
    height: float = 648,
    strokes: Sequence[Sequence[Stroke]] = (),
    images: Sequence[Sequence[Picture]] = (),
    rects: Sequence[Sequence[Shape]] = (),
) -> Path:
    """Write a born-digital PDF (same bytes for the same input) and return `path`.

    `toc` rows are (level, title, 1-based page); `labels` are PyMuPDF page-label rules such as
    `{"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1}`. Test text holds no tabs.
    `strokes` holds one list of drawn lines per page (0.5 pt wide); pages past its end get none.
    `images` and `rects` hold one list per page in the same way.
    """
    doc = pymupdf.open()
    for number, runs in enumerate(pages):
        page = doc.new_page(width=width, height=height)
        for run in runs:
            page.insert_text((run.x, run.y), run.text, fontname=run.font, fontsize=run.size)
        for x0, y0, x1, y1 in strokes[number] if number < len(strokes) else ():
            page.draw_line((x0, y0), (x1, y1), width=0.5)
        for pic in images[number] if number < len(images) else ():
            pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 8, 8))
            pix.clear_with(pic.shade)
            page.insert_image(
                pymupdf.Rect(pic.x0, pic.y0, pic.x1, pic.y1), pixmap=pix, keep_proportion=False
            )
        for x0, y0, x1, y1 in rects[number] if number < len(rects) else ():
            page.draw_rect(
                pymupdf.Rect(x0, y0, x1, y1), color=(0, 0, 0), fill=(0.9, 0.9, 0.9), width=0.5
            )
    if toc:
        doc.set_toc([list(row) for row in toc])
    if labels:
        doc.set_page_labels(list(labels))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(doc.tobytes(no_new_id=True))
    doc.close()
    return path


def make_block(
    page: int,
    order: int,
    text: str,
    *,
    kind: BlockKind = "text",
    bbox: Sequence[float] = (72, 100, 360, 112),
    size: float = 10,
    bold: bool = False,
    mono: bool = False,
    furniture: Furniture | None = None,
) -> Block:
    """A stored block for hand-built fixtures; the id comes from `block_id` of a fixed file hash."""
    box = [float(v) for v in bbox]
    font: FontInfo = {
        "name": "Courier" if mono else ("Helvetica-Bold" if bold else "Helvetica"),
        "size": size,
        "bold": bold,
        "mono": mono,
    }
    return {
        "id": block_id(_PDF_SHA, page, order, box),
        "page": page,
        "order": order,
        "kind": kind,
        "bbox": box,
        "text": text,
        "lines": text.count("\n") + 1,
        "font": font,
        "furniture": furniture,
        "level": None,
        "section": None,
        "whitespace": "text-layer" if kind == "code" else None,
        "table": None,
    }


def make_figure_block(
    page: int,
    order: int,
    *,
    bbox: Sequence[float],
    graphics: Graphics = "image",
    name: str | None = None,
    caption: str | None = None,
    caption_page: int | None = None,
) -> Block:
    """A stored figure block (no text); `caption` is the caption's block id."""
    info: FigureInfo = {
        "graphics": graphics,
        "name": name,
        "caption": caption,
        "caption_page": caption_page,
    }
    block = make_block(page, order, "", kind="figure", bbox=bbox)
    block["figure"] = info
    return block


def make_caption_block(
    page: int,
    order: int,
    text: str,
    *,
    type: Literal["figure", "table", "listing"] = "figure",
    name: str,
    number: str,
    target: str | None = None,
    target_page: int | None = None,
    bbox: Sequence[float] = (72, 100, 360, 112),
) -> Block:
    """A stored caption block; `target` is the id of the figure or table block it names."""
    info: CaptionInfo = {
        "type": type,
        "name": name,
        "number": number,
        "target": target,
        "target_page": target_page,
    }
    block = make_block(page, order, text, kind="caption", bbox=bbox)
    block["caption"] = info
    return block


def make_footnote_block(
    page: int,
    order: int,
    text: str,
    *,
    markers: Sequence[str],
    bbox: Sequence[float] = (72, 560, 360, 580),
    size: float = 8,
) -> Block:
    """A stored footnote block; `markers` are the marks of the notes it holds."""
    block = make_block(page, order, text, kind="footnote", bbox=bbox, size=size)
    block["footnote"] = {"markers": list(markers)}
    return block


def make_reference_block(
    page: int,
    order: int,
    text: str,
    *,
    entry: int,
    starts: Sequence[ReferenceStart] = (),
    bbox: Sequence[float] = (72, 100, 290, 112),
) -> Block:
    """A stored reference block; `entry` owns its first line, `starts` are the entries in it."""
    block = make_block(page, order, text, kind="reference", bbox=bbox)
    block["reference"] = {"entry": entry, "starts": list(starts)}
    return block


def with_notes(block: Block, *links: tuple[str, Block]) -> Block:
    """`block` with one note link per (marker, footnote block)."""
    block["notes"] = [
        {"marker": marker, "target": note["id"], "target_page": note["page"]}
        for marker, note in links
    ]
    return block


def make_job(
    home: Path,
    *,
    pages: list[PageRecord],
    blocks: list[Block],
    sections: Sequence[Section] = (),
    toc_source: TocSource = "none",
    job_id: str = "0123456789abcdef",
    file: str = "book.pdf",
    created_at: str = "2026-01-01T00:00:00+00:00",
) -> Job:
    """Write a finished job folder under `home/jobs/<job_id>/` and return it."""
    job = Job(id=job_id, dir=home / "jobs" / job_id)
    manifest: Manifest = {
        "schema": SCHEMA,
        "extract_schema": EXTRACT_SCHEMA,
        "tool_version": __version__,
        "job": job_id,
        "status": "done",
        "created_at": created_at,
        "seconds": 0.0,
        "source": {
            "path": str(home / file),
            "name": file,
            "size_bytes": 0,
            "sha256": (job_id * 4)[:64],
        },
        "pdf": {
            "page_count": len(pages),
            "title": None,
            "author": None,
            "has_outline": toc_source.startswith("bookmarks"),
            "has_page_labels": any(p["label"] for p in pages),
        },
        "extractor": {"name": "pymupdf", "version": "test", "mupdf": "test", "text_flags": 0},
        "toc_source": toc_source,
        "counts": {
            "pages_without_text": sum(1 for p in pages if p["blocks"] == 0),
            "blocks": len(blocks),
            "code_blocks": sum(1 for b in blocks if b["kind"] == "code"),
            "table_blocks": sum(1 for b in blocks if b["kind"] == "table"),
            "figure_blocks": sum(1 for b in blocks if b["kind"] == "figure"),
            "caption_blocks": sum(1 for b in blocks if b["kind"] == "caption"),
            "footnote_blocks": sum(1 for b in blocks if b["kind"] == "footnote"),
            "reference_entries": sum(
                len(b["reference"]["starts"]) for b in blocks if "reference" in b
            ),
            "furniture_blocks": sum(1 for b in blocks if b["furniture"]),
            "sections": len(sections),
            "dropped_bookmarks": 0,
        },
    }
    write_json(job.path("pages"), pages)
    write_json(job.path("blocks"), blocks)
    write_json(job.path("sections"), list(sections))
    write_json(job.path("manifest"), manifest)  # last, as `index` does
    return job


def run_cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, Any]:
    """Run the CLI in process; returns the exit code and stdout decoded as TOON."""
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, toon_format.loads(out.strip())


STATEMENT_HOLDING_X = (40.0, 200.0, 290.0, 380.0, 470.0)
STATEMENT_HOLDINGS = (
    ("Reksa Dana Melati", "1.250,00", "12.500.000,00", "13.125.000,00", "625.000,00"),
    ("Obligasi Seri A", "10,00", "10.000.000,00", "10.150.000,00", "150.000,00"),
    ("Saham Contoh Tbk", "300,00", "4.500.000,00", "4.275.000,00", "-225.000,00"),
    ("Deposito 3 Bulan", "1,00", "25.000.000,00", "25.312.500,00", "312.500,00"),
)
STATEMENT_TRANSACTION_X = (40.0, 110.0, 290.0, 380.0, 470.0)
STATEMENT_TRANSACTIONS = (
    ("01/12/2026", "Setoran tunai", "0,00", "5.000.000,00", "5.000.000,00"),
    ("03/12/2026", "Pembelian Melati", "2.500.000,00", "0,00", "2.500.000,00"),
    ("05/12/2026", "Bunga deposito", "0,00", "104.166,67", "2.604.166,67"),
    ("08/12/2026", "Biaya administrasi", "12.500,00", "0,00", "2.591.666,67"),
    ("10/12/2026", "Penjualan Saham", "0,00", "1.425.000,00", "4.016.666,67"),
)
STATEMENT_SIZE = (595.0, 842.0)  # make_pdf(..., width=STATEMENT_SIZE[0], height=STATEMENT_SIZE[1])


def table_row(
    y: float, xs: Sequence[float], cells: Sequence[str], font: str = "helv", size: float = 8
) -> list[Text]:
    """One run per non-empty cell, all on the baseline `y`."""
    return [Text(x, y, cell, font, size) for x, cell in zip(xs, cells, strict=True) if cell]


def statement_pages() -> list[list[Text]]:
    """Invented two-page statement. Page 1: a 9x5 holdings table (2 header rows, 2 one-cell
    group rows, a label on two lines with its numbers centred between them, a `Total` row with
    an empty second cell). Page 2: a 6x5 transactions table (1 header row) and a paragraph."""
    xs = STATEMENT_HOLDING_X
    head = ("Efek", "Jumlah Unit", "Nilai Beli", "Nilai Pasar", "Laba/Rugi")
    one = [
        Text(40, 60, "Laporan Portofolio", "hebo", 12),
        Text(40, 80, "Nasabah: Budi Contoh", size=8),
        Text(40, 92, "Periode: 01-10 Desember 2026", size=8),
        *table_row(130, xs, head, "hebo"),
        *table_row(142, xs, ("Security", "Units", "Cost", "Market Value", "Gain/Loss")),
        Text(40, 160, "Reksa Dana", "hebo", 9),
        *table_row(176, xs, STATEMENT_HOLDINGS[0]),
        *table_row(190, xs, STATEMENT_HOLDINGS[1]),
        Text(40, 204, "Saham dan Deposito", "hebo", 9),
        Text(40, 215, "Saham Contoh Tbk -", size=8),
        Text(40, 225, "(kelas reguler)", size=8),
        *table_row(220, xs, ("", *STATEMENT_HOLDINGS[2][1:])),
        *table_row(242, xs, STATEMENT_HOLDINGS[3]),
        *table_row(272, xs, ("Total", "", "52.000.000,00", "52.862.500,00", "862.500,00"), "hebo"),
    ]
    head = ("Tanggal", "Keterangan", "Debit", "Kredit", "Saldo")
    two = [Text(40, 60, "Mutasi Rekening", "hebo", 12)]
    two += table_row(90, STATEMENT_TRANSACTION_X, head, "hebo")
    for i, cells in enumerate(STATEMENT_TRANSACTIONS):
        two += table_row(104 + 13 * i, STATEMENT_TRANSACTION_X, cells)
    notes = (
        "Catatan: laporan ini dibuat untuk pengujian dan tidak memuat data nasabah",
        "yang sebenarnya. Semua nama, tanggal dan angka di halaman ini adalah contoh",
        "buatan dan hanya dipakai untuk memeriksa tata letak tabel pada dokumen.",
    )
    two += [Text(40, 220 + 11 * i, line, size=8) for i, line in enumerate(notes)]
    return [one, two]


def make_table_block(
    page: int,
    order: int,
    rows: Sequence[Sequence[str]],
    *,
    header_rows: int = 0,
    left: float = 72,
    top: float = 100,
    col_width: float = 90,
    row_height: float = 12,
) -> Block:
    """A stored table block on a regular grid; an empty string is an empty cell, no spans."""
    cols = len(rows[0])

    def box(r: int, c: int) -> list[float]:
        x, y = left + c * col_width, top + r * row_height
        return [x, y, x + col_width - 10, y + row_height - 2]

    table: Table = {
        "rows": len(rows),
        "cols": cols,
        "header_rows": header_rows,
        "columns": [" ".join(row[c] for row in rows[:header_rows] if row[c]) for c in range(cols)],
        "col_x": [[box(0, c)[0], box(0, c)[2]] for c in range(cols)],
        "cells": [
            {"row": r, "col": c, "span": 1, "bbox": box(r, c), "text": text}
            for r, row in enumerate(rows)
            for c, text in enumerate(row)
            if text
        ],
        "source": "geometry",
    }
    text = "\n".join("\t".join(row) for row in rows)
    bbox = (left, top, box(0, cols - 1)[2], box(len(rows) - 1, 0)[3])
    block = make_block(page, order, text, kind="table", bbox=bbox, size=8)
    block["table"] = table
    return block
