"""Find a value in a text and measure how much of a set of values a set of texts still holds.

One matching rule serves two jobs: the redaction (a found value is replaced at every place it
stands, design D7) and its self-check and evaluation (does any original remain, design D10).
Standard library and `redact.types` only.

- A text value (name, address, birth data) matches case-insensitively with flexible white space.
- A code value (number, e-mail, identifier) also ignores the separators ` .-/()` between its
  characters, so `3273 0145 0995 0003` and `3273.0145.0995.0003` hold the NIK `3273014509950003`.
- Both match only as a whole: not inside a longer word or number.
"""

import re
import unicodedata
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from math import ceil

from analyze_document_axi.redact.types import TEXT_TYPES, EntityType

_SEPARATORS = " .-/()"
_GAP = r"[\s.\-/()]{0,3}"  # what may stand between two characters of a code value
_NOT_AFTER_ALNUM = r"(?<![^\W_])"  # the previous character is no letter or digit
_NOT_BEFORE_ALNUM = r"(?![^\W_])"  # the next character is no letter or digit
_WORDS = re.compile(r"[^\W\d_]+")
_BREAK = "\x00"  # joins texts into one haystack; no pattern can match across it
MIN_FRAGMENT = 6  # shortest run of a code value that counts as a partial leak
MIN_WORD = 4  # shortest word of a text value that counts as a partial leak


@dataclass(frozen=True)
class Leaks:
    """Distinct values of a document, how many a set of texts holds completely or in part."""

    values: int
    complete: int
    partial: int
    by_type: dict[str, tuple[int, int, int]]  # type -> (values, complete, partial)


def normalize(value: str, type: EntityType) -> str:
    """The key of a value: NFKC, case folded, white space collapsed; a code value also loses
    its separators ` .-/()`."""
    text = " ".join(unicodedata.normalize("NFKC", value).casefold().split())
    if type in TEXT_TYPES:
        return text
    return "".join(ch for ch in text if ch not in _SEPARATORS)


def find(text: str, value: str, type: EntityType) -> list[tuple[int, int]]:
    """Every place of `text` that holds `value`, as (start, end) offsets into `text`."""
    norm = normalize(value, type)
    if not norm:
        return []
    folded, origin = _fold(text)
    found: list[tuple[int, int]] = []
    for hit in _pattern(norm, type not in TEXT_TYPES).finditer(folded):
        if origin is None:
            found.append((hit.start(), hit.end()))
        else:
            found.append((origin[hit.start()], origin[hit.end() - 1] + 1))
    return found


def measure(
    texts: Iterable[str],
    values: Sequence[tuple[EntityType, str]],
    public_words: Collection[str] = (),
) -> Leaks:
    """Count the distinct (type, value) pairs that `texts` hold completely or in part.

    A value leaks completely when `find` hits in any text. Otherwise it leaks in part when a
    fragment hits: for a code value any run of `max(6, ceil(n / 2))` consecutive characters of
    its normalized form (n characters); for a text value any word of at least 4 letters that is
    not in `public_words`, as a whole word.
    """
    haystack = _BREAK.join(_fold(text)[0] for text in texts)
    public = {word.casefold() for word in public_words}
    seen: set[tuple[str, str]] = set()
    totals: dict[str, list[int]] = {}
    for type, value in values:
        norm = normalize(value, type)
        if not norm or (type, norm) in seen:
            continue
        seen.add((type, norm))
        code = type not in TEXT_TYPES
        complete = _pattern(norm, code).search(haystack) is not None
        partial = not complete and _fragment_hit(haystack, norm, code, public)
        row = totals.setdefault(type, [0, 0, 0])
        row[0] += 1
        row[1] += complete
        row[2] += partial
    by_type = {type: (row[0], row[1], row[2]) for type, row in totals.items()}
    return Leaks(
        values=sum(row[0] for row in by_type.values()),
        complete=sum(row[1] for row in by_type.values()),
        partial=sum(row[2] for row in by_type.values()),
        by_type=by_type,
    )


def _fold(text: str) -> tuple[str, list[int] | None]:
    """Lower-case `text` as `normalize` does; also the source offset of every folded character
    (None when folding keeps every offset, as for ASCII)."""
    if text.isascii():
        return text.lower(), None
    chars: list[str] = []
    origin: list[int] = []
    for index, char in enumerate(text):
        piece = unicodedata.normalize("NFKC", char).casefold()
        chars.append(piece)
        origin.extend([index] * len(piece))
    return "".join(chars), origin


@lru_cache(maxsize=2048)
def _pattern(norm: str, code: bool) -> re.Pattern[str]:
    """The whole-value pattern of a normalized value."""
    if code:
        body = _GAP.join(re.escape(char) for char in norm)
    else:
        body = r"\s+".join(re.escape(word) for word in norm.split(" "))
    return re.compile(_NOT_AFTER_ALNUM + body + _NOT_BEFORE_ALNUM)


@lru_cache(maxsize=4096)
def _run_pattern(run: str) -> re.Pattern[str]:
    """A run of a code value; it may stand inside a longer number."""
    return re.compile(_GAP.join(re.escape(char) for char in run))


def _fragment_hit(haystack: str, norm: str, code: bool, public: Collection[str]) -> bool:
    if code:
        size = max(MIN_FRAGMENT, ceil(len(norm) / 2))
        runs = {norm[i : i + size] for i in range(len(norm) - size + 1)}
        return any(_run_pattern(run).search(haystack) for run in runs)
    words = {w for w in _WORDS.findall(norm) if len(w) >= MIN_WORD and w not in public}
    return any(
        re.search(_NOT_AFTER_ALNUM + re.escape(word) + _NOT_BEFORE_ALNUM, haystack)
        for word in words
    )
