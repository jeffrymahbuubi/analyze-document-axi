"""A first or last name that comes back alone in a greeting or a sign-off (design D7).

Name words are ordinary words, so only a line that holds a greeting or a closing phrase and
nothing else is trusted, and only for words of a person's name that a rule found elsewhere.
Standard library and `redact.labels` / `redact.types` only.
"""

import re
from collections.abc import Sequence

from analyze_document_axi.redact.labels import CAP_WORD, SCORE_LABEL, TITLE_WORD
from analyze_document_axi.redact.types import MIN_SCORE, Span, Unit

_MIN_PART = 3
_CLOSING = (
    r"(?:many thanks|thanks(?: again)?|thank you|(?:best|kind|warm)(?: regards| wishes)?|regards"
    r"|cheers|(?:yours )?(?:sincerely|faithfully|truly)|love|salam(?: hangat| hormat)?"
    r"|hormat (?:saya|kami)|terima kasih|wassalam)"
)
_GREETING = r"(?:hi|hello|hey|dear|halo|hai|yth\.?|selamat (?:pagi|siang|sore|malam))"
_TITLE = r"(?:(?:bapak|ibu|bpk|pak|bu|mas|mbak|sdr|mr|mrs|ms|miss|dr)\.?[ \t]+)?"
_NAME = rf"(?P<v>{CAP_WORD}(?: {CAP_WORD})?)"
_SAME_LINE = re.compile(
    rf"(?im)^[ \t]*(?:{_CLOSING}[,!.]?|{_GREETING},?)[ \t]+{_TITLE}(?-i:{_NAME})[,!.:]?[ \t]*$"
)
_CLOSING_LINE = re.compile(rf"(?i)[ \t]*{_CLOSING}[,!.]?[ \t]*")
_NAME_LINE = re.compile(rf"[ \t]*{_NAME}[,.]?[ \t]*")
_TRAILING = ".-'\u2019"


def known_names(units: Sequence[Unit], found: Sequence[Sequence[Span]]) -> list[list[Span]]:
    """Per unit the spans of greeting and sign-off names made of words of a found person."""
    parts = _parts(units, found)
    if not parts:
        return [[] for _ in units]
    result: list[list[Span]] = []
    after_closing = False
    for unit in units:
        if unit.kind != "block":
            after_closing = False
            result.append([])
            continue
        candidates = [(m.start("v"), m.end("v")) for m in _SAME_LINE.finditer(unit.text)]
        offset = 0
        for line in unit.text.split("\n"):
            named = _NAME_LINE.fullmatch(line) if after_closing else None
            if named is not None:
                candidates.append((offset + named.start("v"), offset + named.end("v")))
            after_closing = _CLOSING_LINE.fullmatch(line) is not None
            offset += len(line) + 1
        result.append(_spans(unit.text, candidates, parts))
    return result


def _parts(units: Sequence[Unit], found: Sequence[Sequence[Span]]) -> set[str]:
    """The words of every found person of two or more words that are no title and not short."""
    parts: set[str] = set()
    for unit, spans in zip(units, found, strict=True):
        for span in spans:
            if span.type != "PERSON" or span.score < MIN_SCORE:
                continue
            words = unit.text[span.start : span.end].split()
            if len(words) < 2:
                continue
            for word in words:
                part = word.strip(".,").casefold()
                if sum(c.isalpha() for c in part) >= _MIN_PART and not TITLE_WORD.fullmatch(part):
                    parts.add(part)
    return parts


def _spans(text: str, candidates: Sequence[tuple[int, int]], parts: set[str]) -> list[Span]:
    spans: list[Span] = []
    for start, end in candidates:
        value = text[start:end].rstrip(_TRAILING)
        words = [word.strip(".,").casefold() for word in value.split()]
        if value and all(word in parts for word in words):
            spans.append(Span(start, start + len(value), "PERSON", SCORE_LABEL, "rules"))
    return spans
