"""The plain records the reader fills: lines, raised marks and images (standard library only)."""

import re
from dataclasses import dataclass

_SURROGATES = re.compile("[\ud800-\udfff]")


@dataclass(frozen=True)
class RawLine:
    """One text line as MuPDF gives it; `group` is the index of its MuPDF block on the page."""

    text: str
    bbox: tuple[float, float, float, float]
    font: str
    size: float
    bold: bool
    mono: bool
    group: int
    rebuilt: bool = False  # gaps inside this mono row were rebuilt from positions (pdf/rows.py)


# Two lines of one MuPDF block share a row when their boxes overlap vertically by at least
# this share of the lower box.
SAME_ROW_OVERLAP = 0.5


def same_row(a: RawLine, b: RawLine) -> bool:
    """True when two lines of one MuPDF block sit on the same text row (geometry only)."""
    if a.group != b.group:
        return False
    overlap = min(a.bbox[3], b.bbox[3]) - max(a.bbox[1], b.bbox[1])
    lower = min(a.bbox[3] - a.bbox[1], b.bbox[3] - b.bbox[1])
    return lower > 0 and overlap >= SAME_ROW_OVERLAP * lower


@dataclass(frozen=True)
class RawImage:
    """An embedded image shown on a page."""

    bbox: tuple[float, float, float, float]  # clipped to the page, 1 decimal, positive area
    digest: str  # hex hash of the image content


@dataclass(frozen=True)
class RawMark:
    """A small raised piece of a printed line, such as a footnote mark."""

    text: str
    bbox: tuple[float, float, float, float]  # 1 decimal
    lead: bool  # first inked piece of its line


def clean_text(text: str) -> str:
    """Replace lone surrogates, which a UTF-8 write cannot encode, with U+FFFD."""
    return _SURROGATES.sub("�", text)
