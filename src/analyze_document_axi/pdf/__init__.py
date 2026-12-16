"""PDF extraction: the reader (PyMuPDF) and block formation, behind one entry point."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from analyze_document_axi.contracts import Block, OutlineEntry, PageRecord, Table
from analyze_document_axi.pdf.blocks import form_blocks
from analyze_document_axi.pdf.figures import add_figures
from analyze_document_axi.pdf.reader import RawLine, RawMark, read_pdf
from analyze_document_axi.pdf.rows import join_rows
from analyze_document_axi.pdf.tables import PageTables, detect_tables, place_tables, settle

PROGRESS_EVERY = 50  # pages between progress calls

__all__ = ["Extraction", "extract_pdf"]


@dataclass
class Extraction:
    pages: list[PageRecord]
    blocks: list[Block]  # kind text|code|table; furniture, level and section are not set yet
    outline: list[OutlineEntry]
    pdf: dict[str, Any]
    extractor: dict[str, Any]
    marks: list[list[RawMark]]  # one list per page, in page order


def extract_pdf(
    path: Path,
    pdf_sha256: str,
    progress: Callable[[int, int], None] | None = None,
) -> Extraction:
    """Extract pages, blocks and the outline from a born-digital PDF.

    `progress(done, total)` is called every 50 pages and after the last one. Raises `CliError`
    (code 1) when the file is not a PDF, is password-protected or has no text layer.
    """

    def on_page(done: int, total: int) -> None:
        if progress is not None and (done % PROGRESS_EVERY == 0 or done == total):
            progress(done, total)

    content = read_pdf(path, on_page)
    pages: list[PageRecord] = []
    blocks: list[Block] = []
    detected: list[PageTables | None] = [
        detect_tables(raw.lines, raw.width, raw.height, raw.rules) if raw.rotation == 0 else None
        for raw in content.pages
    ]
    settle(detected)  # a remainder at a page break needs the table on the facing page
    for raw, found in zip(content.pages, detected, strict=True):
        lines: Sequence[RawLine] = raw.lines
        tables: dict[int, Table] = {}
        if found is not None:
            lines, tables = place_tables(found)
        page_blocks = form_blocks(raw.page, join_rows(lines, raw.width), pdf_sha256, tables)
        pages.append(
            {
                "page": raw.page,
                "label": raw.label,
                "width": raw.width,
                "height": raw.height,
                "rotation": raw.rotation,
                "blocks": len(page_blocks),
            }
        )
        blocks.extend(page_blocks)
    blocks = add_figures(pages, blocks, content.pages, pdf_sha256)
    return Extraction(
        pages=pages,
        blocks=blocks,
        outline=content.outline,
        pdf=content.pdf,
        extractor=content.extractor,
        marks=[raw.marks for raw in content.pages],
    )
