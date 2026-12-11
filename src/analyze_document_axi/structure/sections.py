"""Steps 3 and 4 of the structure pass (D6): the section tree.

One source per job: bookmarks when at least one is valid, else headings, else nothing.
"""

import re
from dataclasses import dataclass
from typing import Literal

from analyze_document_axi.contracts import Block, OutlineEntry, PageRecord, Section, TocSource
from analyze_document_axi.structure.headings import (
    MAX_CHARS,
    MAX_LINES,
    NUMBER_PATTERN,
    WORD_NUMBER,
)

# For "one title ends with the other", the shorter side needs at least this many characters.
MIN_SUFFIX_CHARS = 4

_LEADING_NUMBER = re.compile(r"^\d+(?:\.\d+)*\.?(?:\s+|$)")
_DASHES = "\\-\N{EN DASH}\N{EM DASH}"
_AFTER_WORD_NUMBER = re.compile(rf"^[\s.:{_DASHES}]+")
_TRAILING_PUNCT = re.compile(rf"[\s.:;,!?{_DASHES}]+$")
_CHAPTER_NUMBER = re.compile(r"^(?i:chapter)\s+(\d+)\b")


@dataclass
class _Draft:
    level: int
    title: str
    page: int
    source: Literal["bookmark", "heuristic"]
    anchor: Literal["matched", "page", "heading"]
    start: int
    number: tuple[int, ...] | None = None  # section number of a bookmark, for added subsections
    block: int | None = None  # index of the block a matched bookmark is anchored to


def normalise_title(text: str) -> str:
    """Casefold, collapse whitespace, drop a leading number or `Chapter N`, drop trailing marks.

    `_` counts as whitespace, so a file-name bookmark equals its heading.
    """
    flat = " ".join(text.replace("_", " ").split())
    word = WORD_NUMBER.match(flat)
    flat = _AFTER_WORD_NUMBER.sub("", flat[word.end() :]) if word else _LEADING_NUMBER.sub("", flat)
    return _TRAILING_PUNCT.sub("", flat).casefold()


def section_number(text: str) -> tuple[int, ...] | None:
    """Leading section number: `1.7 Foo` is (1, 7), `Chapter 3: X` is (3,), else None.

    `_` counts as whitespace and a label on its own first line counts (`1\\nTitle`).
    """
    flat = " ".join(text.replace("_", " ").split())
    match = NUMBER_PATTERN.match(flat)
    if match:
        return tuple(int(part) for part in match.group(1).split("."))
    chapter = _CHAPTER_NUMBER.match(flat)
    return (int(chapter.group(1)),) if chapter else None


def _matches(block_norm: str, title_norm: str, *, exact: bool) -> bool:
    if not block_norm or not title_norm:
        return False
    if exact:
        return block_norm == title_norm
    if min(len(block_norm), len(title_norm)) < MIN_SUFFIX_CHARS:
        return False
    return block_norm.endswith(title_norm) or title_norm.endswith(block_norm)


def _find_block(blocks: list[Block], indices: list[int], title: str) -> int | None:
    """Index of the block on the page that carries the bookmark title, or None.

    Heading candidates are tried before other short text blocks; within each group an equal
    match beats an "ends with" match. Furniture and code never match.
    """
    title_norm = normalise_title(title)
    usable = [i for i in indices if not blocks[i]["furniture"] and blocks[i]["kind"] != "code"]
    headings = [i for i in usable if blocks[i]["kind"] == "heading"]
    others = [
        i
        for i in usable
        if blocks[i]["kind"] == "text"
        and blocks[i]["lines"] <= MAX_LINES
        and len(blocks[i]["text"]) <= MAX_CHARS
    ]
    for group in (headings, others):
        for exact in (True, False):
            for i in group:
                if _matches(normalise_title(blocks[i]["text"]), title_norm, exact=exact):
                    return i
    return None


def _page_start(
    blocks: list[Block], by_page: dict[int, list[int]], page_numbers: list[int], target: int
) -> int:
    for page in page_numbers:
        if page >= target:
            for i in by_page[page]:
                if not blocks[i]["furniture"]:
                    return i
    return len(blocks)


def _bookmark_drafts(
    pages: list[PageRecord], blocks: list[Block], outline: list[OutlineEntry]
) -> tuple[list[_Draft], int]:
    page_count = max((p["page"] for p in pages), default=0)
    by_page: dict[int, list[int]] = {}
    for i, block in enumerate(blocks):
        by_page.setdefault(block["page"], []).append(i)
    page_numbers = sorted(by_page)
    drafts: list[_Draft] = []
    dropped = 0
    for entry in outline:
        title = " ".join(entry["title"].split())
        target = entry["page"]
        if not title or not 1 <= target <= page_count:
            dropped += 1
            continue
        level = max(1, entry["level"])
        matched = _find_block(blocks, by_page.get(target, []), title)
        if matched is not None:
            blocks[matched]["kind"] = "heading"
            blocks[matched]["level"] = level
            number = section_number(title) or section_number(blocks[matched]["text"])
            drafts.append(
                _Draft(level, title, target, "bookmark", "matched", matched, number, matched)
            )
            continue
        # First block of the page that is not furniture; a page without one borrows a later page.
        start = _page_start(blocks, by_page, page_numbers, target)
        drafts.append(
            _Draft(level, title, target, "bookmark", "page", start, section_number(title))
        )
    return drafts, dropped


def _heading_drafts(blocks: list[Block]) -> list[_Draft]:
    return [
        _Draft(
            block["level"] or 1,
            " ".join(block["text"].split()),
            block["page"],
            "heuristic",
            "heading",
            i,
        )
        for i, block in enumerate(blocks)
        if block["kind"] == "heading"
    ]


def _ends(drafts: list[_Draft], total: int) -> list[int]:
    """End block (exclusive) of each draft span, subsections included; starts must not decrease."""
    ends = [total] * len(drafts)
    open_drafts: list[int] = []
    for k, draft in enumerate(drafts):
        while open_drafts and drafts[open_drafts[-1]].level >= draft.level:
            ends[open_drafts.pop()] = draft.start
        open_drafts.append(k)
    return ends


def _clamp_starts(drafts: list[_Draft]) -> None:
    previous = 0
    for draft in drafts:
        draft.start = previous = max(draft.start, previous)


def _subsection_drafts(blocks: list[Block], drafts: list[_Draft]) -> list[_Draft]:
    """Numbered headings below bookmarks (D2): the number must extend the innermost bookmark's."""
    ends = _ends(drafts, len(blocks))
    anchors = {draft.block for draft in drafts if draft.block is not None}
    best: dict[tuple[int, tuple[int, ...]], tuple[float, _Draft]] = {}
    for i, block in enumerate(blocks):
        if block["kind"] != "heading" or block["furniture"] or i in anchors:
            continue
        match = NUMBER_PATTERN.match(" ".join(block["text"].split()))
        if not match:
            continue
        number = tuple(int(part) for part in match.group(1).split("."))
        parent = next(
            (k for k in range(len(drafts) - 1, -1, -1) if drafts[k].start <= i < ends[k]), None
        )
        if parent is None:
            continue
        base = drafts[parent].number
        if base is None or len(number) <= len(base) or number[: len(base)] != base:
            continue
        level = drafts[parent].level + len(number) - len(base)
        size = block["font"]["size"]
        key = (parent, number)
        if key in best and best[key][0] >= size:  # the first of equal sizes is kept
            continue
        title = " ".join(block["text"].split())
        best[key] = (size, _Draft(level, title, block["page"], "heuristic", "heading", i))
    return [draft for _, draft in best.values()]


def _merge(bookmarks: list[_Draft], headings: list[_Draft], blocks: list[Block]) -> list[_Draft]:
    """Document order; on an equal start the bookmark comes first."""
    for draft in headings:
        blocks[draft.start]["level"] = draft.level
    return sorted([*bookmarks, *headings], key=lambda d: (d.start, d.source != "bookmark"))


def _finish(drafts: list[_Draft], pages: list[PageRecord], blocks: list[Block]) -> list[Section]:
    labels = {p["page"]: p["label"] for p in pages}
    sections: list[Section] = []
    open_sections: list[Section] = []  # ancestors of the next section, outermost first
    previous_start = 0
    for number, draft in enumerate(drafts, start=1):
        start = max(draft.start, previous_start)  # a start before the previous one is clamped
        previous_start = start
        while open_sections and open_sections[-1]["level"] >= draft.level:
            open_sections.pop()["end"] = start
        section: Section = {
            "id": f"s{number}",
            "level": draft.level,
            "title": draft.title,
            "parent": open_sections[-1]["id"] if open_sections else None,
            "page": draft.page,
            "label": labels.get(draft.page),
            "source": draft.source,
            "anchor": draft.anchor,
            "start": start,
            "end": len(blocks),
        }
        sections.append(section)
        open_sections.append(section)
    _assign_blocks(sections, blocks)
    return sections


def _assign_blocks(sections: list[Section], blocks: list[Block]) -> None:
    current = -1
    for index, block in enumerate(blocks):
        while current + 1 < len(sections) and sections[current + 1]["start"] <= index:
            current += 1
        block["section"] = sections[current]["id"] if current >= 0 else None


def build_sections(
    pages: list[PageRecord], blocks: list[Block], outline: list[OutlineEntry]
) -> tuple[list[Section], TocSource, int]:
    """Section tree, its source and the number of dropped bookmarks. Mutates `blocks`."""
    drafts, dropped = _bookmark_drafts(pages, blocks, outline)
    source: TocSource = "bookmarks"
    if drafts:
        _clamp_starts(drafts)
        added = _subsection_drafts(blocks, drafts)
        if added:
            drafts = _merge(drafts, added, blocks)
            source = "bookmarks+headings"
    else:
        drafts = _heading_drafts(blocks)
        source = "heuristic"
    if not drafts:
        source = "none"
    return _finish(drafts, pages, blocks), source, dropped
