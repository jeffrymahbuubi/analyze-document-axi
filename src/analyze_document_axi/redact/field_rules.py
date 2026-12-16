"""Recognizers for field lines that the label lists do not name: `Nama Lengkap :`, `Bill to:`,
`Mailing address:`, a display name before an e-mail address, a number after the word `account`.

A label here is a head word with qualifiers or a party or role phrase (`fields.phrase_kind`).
`find_fields` also returns protected regions, the label words and the first character of a
denied label's value, so that the older recognizers do not read them as values (design D4).
Standard library and `redact` modules only.
"""

import re

from analyze_document_axi.redact.checks import digits_only
from analyze_document_axi.redact.fields import denied, org_like, phrase_kind
from analyze_document_axi.redact.labels import (
    CAP_WORD,
    LOOSE,
    NAME,
    NOT_NAMES,
    NUM_WORD,
    NUMBER,
    SCORE_LABEL,
    TITLE_WORD,
    address_at,
    line_value,
    name_span,
    number_span,
)
from analyze_document_axi.redact.types import EntityType, Span

_SPLIT = " / "
_MIN_BIRTH = 3
_MIN_LETTERS = 3
_MIN_ACCOUNT_DIGITS = 6
_FIELD = re.compile(
    r"(?m)^[ \t]*(?P<label>[^\W\d_][^:\t\n]{0,47}?)(?P<sep>[ \t]*:[ \t]*|\t[ \t]*|[ ]{2,})(?=\S)"
)
_NAME_AT = re.compile(NAME)
_PARTICLE = r"(?:bin|binti|van|von|de|der|den|al|el|di|da|dos|del|la|le|bt|st)"
_ROLE_NAME = re.compile(rf"{CAP_WORD}(?: (?:{_PARTICLE} )?{CAP_WORD}){{0,4}}(?!\w)")
_ROLE_END = re.compile(r"[ \t]*(?:$|\n|[,;<(]|\t|[ ]{2,})")
_DISPLAY = re.compile(
    rf"(?:\"(?P<q>[^\"\n]{{2,60}})\"|(?P<v>{CAP_WORD}(?: (?:{_PARTICLE} )?{CAP_WORD}){{0,4}}))"
    r"[ \t]*<[^<>\s@]+@[^<>\s]+>"
)
_BARE_ACCOUNT = re.compile(
    r"(?<![^\W_])(?:acc(?:oun)?t)\.?" + LOOSE + NUM_WORD + rf"(?P<v>{NUMBER})", re.IGNORECASE
)


def find_fields(text: str) -> tuple[list[Span], list[tuple[int, int]]]:
    """The spans of field lines, display names and accounts, and the regions that no label
    recognizer may start a span in."""
    spans: list[Span] = []
    regions: list[tuple[int, int]] = []
    for found in _FIELD.finditer(text):
        label, end = found.group("label"), found.end()
        label_region = (found.start("label"), found.end("label"))
        if denied(label):
            regions.extend([label_region, (end, end + 1)])
        parsed = [phrase_kind(part) for part in label.split(_SPLIT)]
        kinds = [kind for kind in parsed if kind is not None]
        if len(kinds) != len(parsed) or len({kind[0] for kind in kinds}) != 1:
            continue  # a part names nothing, or the parts name different things
        sure = all(trust == "sure" for _, trust in kinds)
        if not sure and ":" not in found.group("sep"):
            continue
        regions.append(label_region)
        span = _field_value(text, end, kinds[0][0], sure)
        if span is not None:
            spans.append(span)
    spans.extend(_display_names(text))
    spans.extend(_bare_accounts(text))
    return spans, regions


def _field_value(text: str, start: int, kind: EntityType, sure: bool) -> Span | None:
    if kind == "PERSON" and sure:
        value = _NAME_AT.match(text, start)
        return None if value is None else name_span(start, value.group(), marked=True)
    if kind == "PERSON":
        return role_name(text, start)
    if kind == "ADDRESS":
        return address_at(text, start)
    value_at = line_value(text, start)
    if value_at is None or len(value_at.text) < _MIN_BIRTH:
        return None
    return Span(value_at.start, value_at.end, "BIRTH", SCORE_LABEL, "rules")


def role_name(text: str, start: int) -> Span | None:
    """The person's name at `start` when it is the whole field (capitalised words, no
    organisation word, then the end of the line, a comma, a bracket or a wide gap)."""
    found = _ROLE_NAME.match(text, start)
    if found is None or _ROLE_END.match(text, found.end()) is None:
        return None
    words = found.group().split(" ")
    begin = start
    while words and TITLE_WORD.fullmatch(words[0]):
        begin += len(words[0]) + 1
        words = words[1:]
    value = " ".join(words).rstrip(".-'\u2019")
    if (
        not value
        or sum(c.isalpha() for c in value) < _MIN_LETTERS
        or org_like(value)
        or words[0].rstrip(".,").casefold() in NOT_NAMES
    ):
        return None
    return Span(begin, begin + len(value), "PERSON", SCORE_LABEL, "rules")


def _display_names(text: str) -> list[Span]:
    spans: list[Span] = []
    for found in _DISPLAY.finditer(text):
        group = "q" if found.group("q") is not None else "v"
        value = found.group(group)
        if org_like(value) or not any(c.isalpha() for c in value):
            continue
        spans.append(Span(found.start(group), found.end(group), "PERSON", SCORE_LABEL, "rules"))
    return spans


def _bare_accounts(text: str) -> list[Span]:
    spans: list[Span] = []
    for found in _BARE_ACCOUNT.finditer(text):
        value = found.group("v")
        if len(digits_only(value)) < _MIN_ACCOUNT_DIGITS:
            continue
        span = number_span(text, "ACCOUNT", found.start("v"), value)
        if span is not None:
            spans.append(span)
    return spans
