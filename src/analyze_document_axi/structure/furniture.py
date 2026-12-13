"""Step 1 of the structure pass (D6): mark running headers and footers.

A block is a candidate when it is short and sits in the top or bottom band of an unrotated page.
Candidates whose normalised text repeats on enough pages in the same band are marked.
A second rule marks heads that change per page: a candidate whose first or last token is the page's
own label or number, with such candidates at the same height on enough pages.
A block set clearly larger than the body text (the heading size rule) is never a candidate:
running headers are body size or smaller, while chapter titles near the top of a page are larger.
"""

import re

from analyze_document_axi.contracts import Block, Furniture, PageRecord
from analyze_document_axi.structure.headings import SIZE_RATIO, SIZE_STEP, body_size

# Fraction of the page height that counts as the top or the bottom band (vertical centre).
ZONE_FRACTION = 0.12
# A signature must be seen on at least this many distinct pages.
MIN_PAGES = 3
# Candidates are at most this long.
MAX_LINES = 2
MAX_CHARS = 120
# Own-number running heads must sit at the same height, top edge within this many points.
Y_TOLERANCE = 3.0

_DIGITS = re.compile(r"\d+")
# Whole-word roman numerals (non-empty), matched on casefolded text.
_ROMAN = re.compile(r"\bm{0,3}(?:cm|cd|d?c{0,3})(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})\b")


def _round_size(size: float) -> float:
    # Same rounding as `headings`, which keeps its helper private.
    return round(size / SIZE_STEP) * SIZE_STEP


def signature(text: str) -> str:
    """Casefolded text with whitespace collapsed and digit runs and roman numerals as `#`."""
    folded = " ".join(text.casefold().split())
    # The pattern can match the empty string; only a non-empty match is a numeral.
    return _ROMAN.sub(lambda m: "#" if m.group() else "", _DIGITS.sub("#", folded))


def _zone(block: Block, page: PageRecord) -> Furniture | None:
    height = page["height"]
    if not height or height <= 0:
        return None
    centre = (block["bbox"][1] + block["bbox"][3]) / 2 / height
    if centre <= ZONE_FRACTION:
        return "header"
    if centre >= 1 - ZONE_FRACTION:
        return "footer"
    return None


def carries_own_number(text: str, page: PageRecord) -> bool:
    """True when the first or last token is the page's printed label or its physical number.

    Tokens are whitespace-separated and compared as they are (casefolded); tokens without a
    letter or digit are ignored, so `- 3 -` counts but a sentence ending in `5.` does not.
    """
    tokens = [t for t in text.split() if any(c.isalnum() for c in t)]
    if not tokens:
        return False
    own = {str(page["page"])}
    if page["label"]:
        own.add(page["label"].casefold())
    return tokens[0].casefold() in own or tokens[-1].casefold() in own


def _candidate_zone(block: Block, page: PageRecord | None, body: float | None) -> Furniture | None:
    """The band of a block that may be furniture, or None when it cannot be."""
    if body is not None and _round_size(block["font"]["size"]) >= body * SIZE_RATIO - 1e-9:
        return None
    if page is None or page["rotation"] != 0:
        return None
    if block["lines"] > MAX_LINES or len(block["text"]) > MAX_CHARS or not block["text"].strip():
        return None
    return _zone(block, page)


def _mark_own_number_heads(own: dict[Furniture, list[Block]]) -> None:
    """Mark own-number candidates that have same-height peers on `MIN_PAGES` or more pages."""
    for zone, group in own.items():
        for block in group:
            top = block["bbox"][1]
            pages = {b["page"] for b in group if abs(b["bbox"][1] - top) <= Y_TOLERANCE}
            if len(pages) >= MIN_PAGES:
                block["furniture"] = zone


def mark_furniture(pages: list[PageRecord], blocks: list[Block]) -> int:
    """Set `furniture` on running heads and feet; returns the marked blocks, each counted once."""
    by_page = {p["page"]: p for p in pages}
    candidates: dict[tuple[Furniture, str], list[Block]] = {}
    own: dict[Furniture, list[Block]] = {}
    for block in blocks:
        block["furniture"] = None
    # Same body size as the heading step; computed before any block is marked.
    body = body_size(blocks)
    for block in blocks:
        page = by_page.get(block["page"])
        zone = _candidate_zone(block, page, body)
        if zone is None or page is None:
            continue
        candidates.setdefault((zone, signature(block["text"])), []).append(block)
        if carries_own_number(block["text"], page):
            own.setdefault(zone, []).append(block)
    for (zone, _), group in candidates.items():
        if len({b["page"] for b in group}) >= MIN_PAGES:
            for block in group:
                block["furniture"] = zone
    _mark_own_number_heads(own)
    return sum(1 for block in blocks if block["furniture"] is not None)
