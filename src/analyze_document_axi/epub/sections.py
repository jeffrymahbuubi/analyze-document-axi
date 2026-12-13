"""The section tree of an EPUB job (design D14): navigation entries, else heading blocks.

A navigation entry starts its section at the first block at or after the element its fragment
names (`anchor: matched`), or at the first block of the target document (`anchor: page`). An entry
that points outside the spine, has no title, or starts before the previous kept entry is dropped
and counted. No block is changed except `Block.section`.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from analyze_document_axi.contracts import Block, Section, TocSource
from analyze_document_axi.epub.package import NavEntry, SpineItem


@dataclass
class _Draft:
    level: int
    title: str
    start: int  # index of the first block of the section (len(blocks) when none follows)
    page: int  # page of the target document
    source: Literal["nav", "heading"]
    anchor: Literal["matched", "page", "heading"]


def _nav_drafts(
    toc: list[NavEntry],
    spine: list[SpineItem],
    starts: Mapping[int, int],
    anchors: Mapping[int, Mapping[str, int]],
) -> tuple[list[_Draft], int]:
    page_of: dict[str, int] = {}
    for item in spine:
        page_of.setdefault(item.href, item.page)
    drafts: list[_Draft] = []
    dropped = 0
    previous = 0
    for entry in toc:
        title = " ".join(entry.title.split())
        page = page_of.get(entry.href) if entry.href is not None else None
        if page is None or not title:
            dropped += 1
            continue
        found = anchors.get(page, {}).get(entry.fragment or "")
        start = starts[page] + (found if found is not None else 0)
        if start < previous:
            dropped += 1
            continue
        previous = start
        anchor: Literal["matched", "page"] = "matched" if found is not None else "page"
        drafts.append(_Draft(max(1, entry.level), title, start, page, "nav", anchor))
    return drafts, dropped


def _heading_drafts(blocks: list[Block]) -> list[_Draft]:
    drafts: list[_Draft] = []
    for index, block in enumerate(blocks):
        title = " ".join(block["text"].split())
        if block["kind"] == "heading" and title:
            drafts.append(
                _Draft(block["level"] or 1, title, index, block["page"], "heading", "heading")
            )
    return drafts


def _finish(drafts: list[_Draft], blocks: list[Block]) -> list[Section]:
    sections: list[Section] = []
    open_sections: list[Section] = []  # ancestors of the next section, outermost first
    for number, draft in enumerate(drafts, start=1):
        while open_sections and open_sections[-1]["level"] >= draft.level:
            open_sections.pop()["end"] = draft.start
        first = blocks[draft.start] if draft.start < len(blocks) else None
        section: Section = {
            "id": f"s{number}",
            "level": draft.level,
            "title": draft.title,
            "parent": open_sections[-1]["id"] if open_sections else None,
            "page": first["page"] if first else draft.page,
            "label": first.get("loc", {}).get("label") if first else None,
            "source": draft.source,
            "anchor": draft.anchor,
            "start": draft.start,
            "end": len(blocks),
        }
        sections.append(section)
        open_sections.append(section)
    current = -1
    for index, block in enumerate(blocks):
        while current + 1 < len(sections) and sections[current + 1]["start"] <= index:
            current += 1
        block["section"] = sections[current]["id"] if current >= 0 else None
    return sections


def build_epub_sections(
    toc: list[NavEntry],
    toc_source: Literal["nav", "ncx", "none"],
    spine: list[SpineItem],
    blocks: list[Block],
    starts: Mapping[int, int],
    anchors: Mapping[int, Mapping[str, int]],
) -> tuple[list[Section], TocSource, int]:
    """Section tree, its source and the number of dropped entries. Sets `Block.section`.

    `starts[page]` is the index in `blocks` of the first block of that page's document and
    `anchors[page]` maps the element ids of the document to block indices within it.
    """
    drafts: list[_Draft] = []
    dropped = 0
    source: TocSource = "none"
    if toc_source != "none":
        drafts, dropped = _nav_drafts(toc, spine, starts, anchors)
        source = toc_source
    if not drafts:
        drafts = _heading_drafts(blocks)
        source = "headings" if drafts else "none"
    return _finish(drafts, blocks), source, dropped
