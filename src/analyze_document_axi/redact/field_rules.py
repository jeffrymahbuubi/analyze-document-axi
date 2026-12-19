"""Recognizers for field lines that the label lists do not name: `Nama Lengkap :`, `Bill to:`,
`Mailing address:`, a display name before an e-mail address, a number after the word `account`.

A label here is a head word with qualifiers or a party or role phrase (`fields.phrase_kind`).
`find_fields` also returns protected regions, the label words and the first character of a
denied label's value, so that the older recognizers do not read them as values (design D4).
Standard library and `redact` modules only.
"""

import re

from analyze_document_axi.redact.checks import digits_only
from analyze_document_axi.redact.code_fields import code_field_span
from analyze_document_axi.redact.fields import (
    ADDRESS_HEADS,
    BIRTH_WORDS,
    NAME_HEADS,
    NONPERSON,
    NUMBER_WORDS,
    denied,
    org_like,
    phrase_kind,
    tokens,
)
from analyze_document_axi.redact.label_words import HEADER_WORDS, NOT_VALUES
from analyze_document_axi.redact.labels import (
    CAP_WORD,
    LOOSE,
    MONEY_HEADER,
    NAME,
    NOT_NAMES,
    NUM_WORD,
    NUMBER,
    SCORE_LABEL,
    TITLE_WORD,
    address_at,
    column_kind,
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
_CELL_END = re.compile(r"\t|[ ]{2,}|\n")
_BARE_ACCOUNT = re.compile(
    r"(?<![^\W_])(?:acc(?:oun)?t)\.?" + LOOSE + NUM_WORD + rf"(?P<v>{NUMBER})", re.IGNORECASE
)


def find_fields(text: str) -> tuple[list[Span], list[tuple[int, int]]]:
    """The spans of field lines, display names and accounts, and the regions that no label
    recognizer may start a span in."""
    spans: list[Span] = []
    regions: list[tuple[int, int]] = []
    headings: set[int] = set()  # where a value would start that is a column heading
    for found in _FIELD.finditer(text):
        label, end = found.group("label"), found.end()
        if ":" not in found.group("sep") and heading_cell(
            _CELL_END.split(text[end:], maxsplit=1)[0]
        ):
            headings.add(end)
            regions.append((end, end + 1))
        label_region = (found.start("label"), found.end("label"))
        if denied(label):
            regions.extend([label_region, (end, end + 1)])
        parsed = [phrase_kind(part) for part in label.split(_SPLIT)]
        kinds = [kind for kind in parsed if kind is not None]
        if len(kinds) != len(parsed) or len({kind[0] for kind in kinds}) != 1:
            code = None if denied(label) else code_field_span(text, label, end)
            if code is not None:
                spans.append(code)
            continue  # a part names nothing, or the parts name different things
        sure = all(trust == "sure" for _, trust in kinds)
        sep = found.group("sep")
        if not sure and ":" not in sep:
            span = _column_gap_name(text, end) if "\t" in sep else None
            if span is not None:
                regions.append(label_region)
                spans.append(span)
            continue
        regions.append(label_region)
        span = _field_value(text, end, kinds[0][0], sure)
        if span is not None:
            spans.append(span)
    spans = [span for span in spans if span.start not in headings]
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


def header_like(value: str) -> bool:
    """Whether a value reads as another label or a column heading, not as a name."""
    words = set(tokens(value))
    heads = (
        NOT_VALUES
        | NONPERSON
        | HEADER_WORDS
        | NUMBER_WORDS
        | NAME_HEADS
        | ADDRESS_HEADS
        | BIRTH_WORDS
    )
    return bool(words & heads) or phrase_kind(value) is not None


def heading_cell(cell: str) -> bool:
    """Whether a cell is a column heading the rules know: no digit, and a heading that names an
    entity type, a money heading, or a word of a label or a column heading."""
    body = cell.strip()
    return (
        bool(body)
        and not any(c.isdigit() for c in body)
        and (
            column_kind(body) is not None
            or MONEY_HEADER.search(body) is not None
            or header_like(body)
        )
    )


def whole_name(text: str) -> bool:
    """Whether a line is a person's name of two or more words and nothing else, and reads as no
    heading (a title before it and punctuation after it may stand)."""
    body = text.strip()
    span = role_name(body, 0)
    if span is None or body[span.end :].strip(" \t.-'\u2019"):
        return False
    value = body[span.start : span.end]
    return " " in value and not header_like(value)


def _column_gap_name(text: str, start: int) -> Span | None:
    """A role label and its value in two columns of one row, without a colon: the value must be
    a name of at least two words, reach the end of the line and read as no heading."""
    span = role_name(text, start)
    if span is None:
        return None
    value = text[span.start : span.end]
    rest = text[span.end :].split("\n", 1)[0]
    if " " not in value or rest.strip(" \t.-'\u2019") or header_like(value):
        return None
    return span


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
