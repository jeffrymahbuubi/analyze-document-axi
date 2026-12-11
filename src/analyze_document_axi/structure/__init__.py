"""Structure pass (D6): furniture, headings and the section tree, over stored shapes only."""

from analyze_document_axi.contracts import Block, OutlineEntry, PageRecord, Section, TocSource
from analyze_document_axi.structure.furniture import mark_furniture
from analyze_document_axi.structure.headings import detect_headings, join_heading_labels
from analyze_document_axi.structure.sections import build_sections

__all__ = ["build_structure"]


def build_structure(
    pages: list[PageRecord], blocks: list[Block], outline: list[OutlineEntry]
) -> tuple[list[Section], TocSource, int]:
    """Mark furniture, find headings, build sections, join number labels in heading blocks.

    Mutates `blocks`; the last result is the number of dropped bookmarks.
    """
    mark_furniture(pages, blocks)
    detect_headings(blocks)
    result = build_sections(pages, blocks, outline)
    join_heading_labels(blocks)
    return result
