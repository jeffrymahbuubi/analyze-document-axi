"""Field lines whose label holds a code label among other words (`NIS anak :`, `Passport (if
any):`, `Rek. Tujuan:`): the whole field must have the shape of the type.

The label lists and the deny list are in `label_words`; a label for a date, an amount, a kind,
a limit or a document number gives no value (design D2, D3).
"""

import re

from analyze_document_axi.redact.fields import NAME_HEADS, tokens
from analyze_document_axi.redact.label_words import ACCOUNT_HEADS, CODE_DENY, ID_NOUN
from analyze_document_axi.redact.labels import (
    LABEL_RES,
    MONEY_HEADER,
    cell_fits,
    line_value,
    number_span,
)
from analyze_document_axi.redact.patterns import after_currency, is_amount_or_date
from analyze_document_axi.redact.types import EntityType, Span

_BRACKETS = re.compile(r"[()\[\]]")
_ID_NOUN_RE = re.compile(rf"(?<![^\W_]){ID_NOUN}(?![^\W_])", re.IGNORECASE)
_NUMBER_TOKENS = frozenset({"#", "id", "no", "nomor", "num", "number", "kode", "code"})
_CODE_TYPES: tuple[EntityType, ...] = (
    "NIK",
    "KK",
    "NIP",
    "NPWP",
    "PASSPORT",
    "ACCOUNT",
    "CARD",
    "ID",
    "PHONE",
    "EMAIL",
)
_MAX_TOKENS = 6
_MIN_FIELD_ID = 5
_MIN_HEAD_DIGITS = 6


def code_field_span(text: str, label: str, start: int) -> Span | None:
    """The value of a field line whose label holds a code label among other words: the whole
    field must have the shape of the type. `start` is the first character after the separator."""
    plain = _BRACKETS.sub(" ", label)
    words = tokens(plain)
    if MONEY_HEADER.search(plain) or set(words) & CODE_DENY or len(words) > _MAX_TOKENS:
        return None
    found: list[tuple[int, EntityType]] = []
    for kind in _CODE_TYPES:
        for hit in LABEL_RES[kind].finditer(plain):
            found.append((hit.end() - hit.start(), kind))
    if set(words) & _NUMBER_TOKENS and _ID_NOUN_RE.search(plain):
        found.append((0, "ID"))
    if set(words) & ACCOUNT_HEADS and not set(words) & NAME_HEADS:
        found.append((0, "ACCOUNT"))
    value = line_value(text, start)
    if value is None:
        return None
    body = value.text.rstrip(".,;")
    for _, kind in sorted(found, key=lambda item: -item[0]):  # the longest label first
        if not cell_fits(kind, body) or is_amount_or_date(body) or after_currency(text, start):
            continue
        if kind == "ID" and sum(c.isalnum() for c in body) < _MIN_FIELD_ID:
            continue
        if kind == "ACCOUNT" and sum(c.isdigit() for c in body) < _MIN_HEAD_DIGITS:
            continue
        return number_span(text, kind, start, body)
    return None
