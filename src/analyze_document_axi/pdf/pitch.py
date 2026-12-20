"""Fixed-pitch fonts found by measure (fix-book-captions-listings-code, rules M1 to M3).

A font whose name and flags do not say monospaced is fixed pitch when its text has the same width
per character in enough different pieces. Lines in such a font become `mono`, so they form code
blocks. Standard library and `pdf/raw.py` only: the reader hands over plain span dicts.
"""

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, cast

from analyze_document_axi.pdf.raw import RawLine

MIN_SAMPLE_CHARS = 8  # characters other than white space that a span needs to be a sample
MIN_SAMPLES = 5  # different samples (digits masked) a font needs
MAX_SPREAD = 0.005  # highest value may exceed the lowest by this share
SHORT_SPAN = 2  # a span of at most this many characters does not break a fixed-pitch line

_DIGITS = re.compile(r"\d")


@dataclass
class _Font:
    low: float
    high: float
    keys: set[str]
    spread_ok: bool = True


@dataclass(frozen=True)
class _Piece:
    """One inked span of a kept line."""

    font: str
    named: bool  # monospaced by name or flag
    short: bool  # at most SHORT_SPAN characters


class PitchTable:
    def __init__(self, named: Callable[[str, int], bool]) -> None:
        self._named = named
        self._fonts: dict[str, _Font] = {}
        self._lines: list[tuple[_Piece, ...]] = []

    def add_line(self, spans: Sequence[Mapping[str, Any]]) -> None:
        """Take the spans of one kept line, in the order the reader keeps its lines (M1)."""
        pieces: list[_Piece] = []
        for span in spans:
            text = str(span["text"])
            stripped = text.strip()
            if not stripped:
                continue
            font, flags, size = str(span["font"]), int(span["flags"]), float(span["size"])
            named = self._named(font, flags)
            pieces.append(_Piece(font, named, len(stripped) <= SHORT_SPAN))
            if not named and size > 0 and len("".join(text.split())) >= MIN_SAMPLE_CHARS:
                x0, _, x1, _ = cast(Sequence[float], span["bbox"])
                self._sample(font, (x1 - x0) / len(text) / size, _DIGITS.sub("0", stripped))
        self._lines.append(tuple(pieces))

    def _sample(self, font: str, value: float, key: str) -> None:
        entry = self._fonts.get(font)
        if entry is None:
            self._fonts[font] = _Font(value, value, {key})
            return
        if not entry.spread_ok:
            return
        entry.low, entry.high = min(entry.low, value), max(entry.high, value)
        entry.keys.add(key)
        if entry.high - entry.low > MAX_SPREAD * entry.low:
            entry.spread_ok = False  # the spread only grows: this font is never fixed
            entry.keys.clear()

    def fixed_fonts(self) -> frozenset[str]:
        """The fonts with at least MIN_SAMPLES keys and a spread within MAX_SPREAD (M2)."""
        return frozenset(
            name
            for name, entry in self._fonts.items()
            if entry.spread_ok and len(entry.keys) >= MIN_SAMPLES
        )

    def mark(self, pages: Iterable[list[RawLine]]) -> int:
        """Make fixed-pitch lines `mono` in place (M3); return how many lines changed.

        `pages` holds the line lists in reading order: their lines are, in order, the lines
        `add_line` was called for.
        """
        fixed = self.fixed_fonts()
        changed, index = 0, 0
        for lines in pages:
            for position, line in enumerate(lines):
                if index >= len(self._lines):
                    raise ValueError("more lines than add_line calls")
                pieces = self._lines[index]
                index += 1
                if line.mono or not line.text.strip() or not self._is_fixed(pieces, fixed):
                    continue
                lines[position] = replace(line, mono=True)
                changed += 1
        if index != len(self._lines):
            raise ValueError("fewer lines than add_line calls")
        return changed

    @staticmethod
    def _is_fixed(pieces: tuple[_Piece, ...], fixed: frozenset[str]) -> bool:
        if not any(p.font in fixed for p in pieces):
            return False
        return all(p.font in fixed or p.named or p.short for p in pieces)
