"""Recognizers that need no label: e-mail, card, IBAN, NIK, punctuated NPWP and phone numbers.

Scores follow design D11. Amounts and dates are never number candidates (D12): a token shaped
like an amount or a date, or standing right after a currency, is skipped.
"""

import re

from analyze_document_axi.redact.checks import digits_only, iban_ok, luhn_ok, nik_ok
from analyze_document_axi.redact.types import EntityType, Span

SCORE_EMAIL = 0.95
SCORE_CHECKED = 0.9
SCORE_PATTERN = 0.8
SCORE_NIK_BARE = 0.6

EMAIL_RE = re.compile(
    r"(?<![\w.%+\-])[\w.%+\-]+@[\w\-]+(?:\.[\w\-]+)*\.[A-Za-z]{2,}(?!\w)",
)
_NPWP = re.compile(r"(?<![\w.\-])\d{2}\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3}(?![\w\-]|\.\d)")
_MASKED_CARD = re.compile(r"(?<!\w)\d{4}[ \-]?[*xX]{4}[ \-]?[*xX]{4}[ \-]?\d{4}(?!\w)")
_IBAN = re.compile(r"(?<!\w)[A-Z]{2}\d{2}[A-Z0-9]{11,30}(?!\w)")
_IBAN_GROUPS = re.compile(r"(?<!\w)[A-Z]{2}\d{2}(?: [A-Z0-9]{4}){2,7}(?: [A-Z0-9]{1,3})?(?!\w)")
# a run of digit groups joined by single separators; not after a word, a dot or a hyphen
_RUN = re.compile(r"(?<![\w.,/\-])\+?\d+(?:[ .\-]\d+)*(?!\w|[.,]\d)")
_MONEY = re.compile(r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+[.,]\d{1,2}")
_DATE = re.compile(
    r"\d{4}[\-/.]\d{1,2}[\-/.]\d{1,2}|\d{1,2}[\-/.]\d{1,2}[\-/.]\d{2,4}|\d{1,2}[\-/.]\d{1,2}"
)
_CURRENCY = re.compile(r"(?:rp|idr|usd|eur|sgd|myr|aud|jpy|gbp|[$€£])\.?\s*$", re.IGNORECASE)
_ISBN = re.compile(r"(?<![\w-])(?:e-)?isbn(?:[- ]?1[03])?\s*:?\s*$", re.IGNORECASE)
_MOBILE = re.compile(r"(?:628|08)\d{8,11}")
_TRUNK_MOBILE = re.compile(r"0[79]\d{9}")  # 11 digits from 07 or 09: a mobile number abroad
_MIN_DISTINCT = 3
_MAX_GROUPS = 8
# 10 to 16 digits in groups of four with single spaces; the last group has 1 to 4 digits
_GROUPED = re.compile(r"(?<![\w.,])\d{4}(?: \d{4}){1,2}(?: \d{1,4})?(?!\w|[.,]\d)")
_YEAR = re.compile(r"(?:19|20)\d\d")
SCORE_GROUPED = 0.6


def is_amount_or_date(token: str) -> bool:
    """Whether a token of digits and separators reads as an amount or a date (D12)."""
    token = token.strip()
    return bool(_MONEY.fullmatch(token) or _DATE.fullmatch(token))


def after_currency(text: str, start: int) -> bool:
    """Whether a currency code or sign stands right before `start`."""
    return bool(_CURRENCY.search(text[max(0, start - 8) : start]))


def find_patterns(text: str) -> list[Span]:
    """Every value of `text` that a recognizer finds without a label."""
    spans: list[Span] = []
    for match in EMAIL_RE.finditer(text):
        spans.append(_span(match.start(), match.end(), "EMAIL", SCORE_EMAIL))
    for match in _NPWP.finditer(text):
        spans.append(_span(match.start(), match.end(), "NPWP", SCORE_CHECKED))
    for match in _MASKED_CARD.finditer(text):
        spans.append(_span(match.start(), match.end(), "CARD", SCORE_PATTERN))
    spans.extend(_ibans(text))
    claimed = [(s.start, s.end) for s in spans]
    for run in _RUN.finditer(text):
        if _ISBN.search(text[max(0, run.start() - 12) : run.start()]):
            continue  # a book number, never a personal value
        spans.extend(_run_spans(text, run.start(), run.end(), claimed))
    spans.extend(_grouped(text, spans))
    return spans


def _grouped(text: str, found: list[Span]) -> list[Span]:
    """Account numbers printed in groups of four, where no other recognizer claimed the place
    (a card, an identity number, a phone number, an amount, a date or a price are not them)."""
    spans: list[Span] = []
    for match in _GROUPED.finditer(text):
        token = match.group()
        digits = digits_only(token)
        if not 10 <= len(digits) <= 16 or len(set(digits)) < 2:
            continue
        if is_amount_or_date(token) or after_currency(text, match.start()):
            continue
        if all(_YEAR.fullmatch(group) for group in token.split(" ")):
            continue  # a row of years
        if any(match.start() < s.end and s.start < match.end() for s in found):
            continue
        spans.append(_span(match.start(), match.end(), "ACCOUNT", SCORE_GROUPED))
    return spans


def _span(start: int, end: int, type: EntityType, score: float) -> Span:
    return Span(start, end, type, score, "rules")


def _ibans(text: str) -> list[Span]:
    """IBANs written in one piece or in groups of four; the longest run of groups that passes."""
    found = [
        _span(m.start(), m.end(), "IBAN", SCORE_CHECKED)
        for m in _IBAN.finditer(text)
        if iban_ok(m.group())
    ]
    for match in _IBAN_GROUPS.finditer(text):
        groups = match.group().split(" ")
        for size in range(len(groups), 2, -1):
            if iban_ok("".join(groups[:size])):
                end = match.start() + len(" ".join(groups[:size]))
                found.append(_span(match.start(), end, "IBAN", SCORE_CHECKED))
                break
    return found


def _run_spans(text: str, start: int, end: int, claimed: list[tuple[int, int]]) -> list[Span]:
    """Classify a run of digit groups, or the longest windows of its groups that fit a type."""
    groups = [(m.start() + start, m.end() + start) for m in re.finditer(r"\S+", text[start:end])]
    found: list[Span] = []
    taken = list(claimed)
    for size in range(min(len(groups), _MAX_GROUPS), 0, -1):
        for first in range(len(groups) - size + 1):
            lo, hi = groups[first][0], groups[first + size - 1][1]
            if any(lo < b and a < hi for a, b in taken):
                continue
            hit = classify(text[lo:hi])
            if hit is None or after_currency(text, lo):
                continue
            taken.append((lo, hi))
            found.append(_span(lo, hi, hit[0], hit[1]))
    return found


def classify(token: str) -> tuple[EntityType, float] | None:
    """The type and score of a token of digit groups, or None when no recognizer claims it."""
    if is_amount_or_date(token):
        return None
    digits = digits_only(token)
    if len(set(digits)) < 2:
        return None
    if 13 <= len(digits) <= 19 and luhn_ok(digits):
        return "CARD", SCORE_CHECKED
    if nik_ok(digits):
        return "NIK", SCORE_NIK_BARE
    if _MOBILE.fullmatch(digits) or (token.startswith("+") and 8 <= len(digits) <= 15):
        return "PHONE", SCORE_PATTERN
    if _TRUNK_MOBILE.fullmatch(digits) and len(set(digits)) >= _MIN_DISTINCT:
        return "PHONE", SCORE_PATTERN
    return None
