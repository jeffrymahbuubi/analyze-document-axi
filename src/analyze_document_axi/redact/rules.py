"""The rule detector: every recognizer on every unit, one list of spans per unit.

Imports the standard library and `redact` modules only (no `pymupdf`, no `torch`).
"""

from collections.abc import Sequence

from analyze_document_axi.redact.field_rules import find_fields, role_name
from analyze_document_axi.redact.fields import phrase_kind
from analyze_document_axi.redact.known_names import known_names
from analyze_document_axi.redact.labels import MONEY_HEADER, cell_span, column_kind, find_labelled
from analyze_document_axi.redact.layout import label_kind
from analyze_document_axi.redact.patterns import find_patterns
from analyze_document_axi.redact.text_rows import CELL_GAP, stack_span
from analyze_document_axi.redact.types import ENTITY_TYPES, Span, Unit


class RulesDetector:
    """Rule recognizers behind the `Detector` protocol (design D1): no model, no network."""

    name = "rules"
    pin: dict[str, str] | None = None

    def detect(self, units: Sequence[Unit]) -> list[list[Span]]:
        found = [detect_unit(unit) for unit in units]
        more = known_names(units, found)
        return [_merge([*a, *b]) if b else a for a, b in zip(found, more, strict=True)]


def detect_unit(unit: Unit) -> list[Span]:
    """The spans of one unit: a money column gives none; a named column marks its cells, and a
    label beside or above a line of a block marks that line the same way."""
    if unit.kind == "cell" and MONEY_HEADER.search(unit.context):
        return []
    if unit.kind == "block" and unit.columns:
        return _row_spans(unit)
    fields, protected = find_fields(unit.text)
    labelled = [*find_labelled(unit.text), *fields]
    spans = [s for s in labelled if not any(a <= s.start < b for a, b in protected)]
    spans.extend(find_patterns(unit.text))
    if unit.kind == "cell":
        kind = column_kind(unit.context)
        span = None if kind is None else cell_span(unit.text, kind)
        if span is not None:
            spans.append(span)
    spans.extend(_beside_spans(unit))
    spans.extend(_stack_spans(unit))
    return _merge(spans)


def _row_spans(unit: Unit) -> list[Span]:
    """A row of a text table: every cell is judged like a table cell under its heading."""
    cells = unit.text.split(CELL_GAP)
    if len(cells) != len(unit.columns):
        return detect_unit(Unit(unit.kind, unit.index, unit.cell, unit.text))
    spans: list[Span] = []
    offset = 0
    for cell, heading in zip(cells, unit.columns, strict=True):
        for span in detect_unit(Unit("cell", unit.index, -1, cell, heading)):
            spans.append(
                Span(span.start + offset, span.end + offset, span.type, span.score, span.detector)
            )
        offset += len(cell) + 1
    return _merge(spans)


def _stack_spans(unit: Unit) -> list[Span]:
    """The value of each stacked line whose label is joined to it by one space."""
    spans: list[Span] = []
    offset = 0
    for number, line in enumerate(unit.text.split("\n")):
        span = stack_span(line) if number < len(unit.stacked) and unit.stacked[number] else None
        if span is not None:
            spans.append(
                Span(span.start + offset, span.end + offset, span.type, span.score, "rules")
            )
        offset += len(line) + 1
    return spans


def _beside_spans(unit: Unit) -> list[Span]:
    """The value of each line of a block that has a label beside or above it (rule R1)."""
    spans: list[Span] = []
    offset = 0
    for number, line in enumerate(unit.text.split("\n")):
        label = unit.beside[number] if number < len(unit.beside) else ""
        kind = label_kind(label) if label else None
        if kind is None:
            span = None
        elif _is_role(label):
            span = _role_line(line)
        else:
            span = cell_span(line, kind)
        if span is not None:
            spans.append(
                Span(span.start + offset, span.end + offset, span.type, span.score, "rules")
            )
        offset += len(line) + 1
    return spans


def _is_role(label: str) -> bool:
    """Whether a part of a label line is a party or role phrase (`Bill to:`, `Penerima`)."""
    parts = label.strip().removesuffix(":").split(" / ")
    return any((kind := phrase_kind(part)) is not None and kind[1] == "role" for part in parts)


def _role_line(line: str) -> Span | None:
    """A line below or beside a role label is a value only when it is a name and nothing else
    (a title before it and punctuation after it may stay)."""
    body = line.strip()
    if not body:
        return None
    lead = line.index(body)
    span = role_name(line, lead)
    return span if span is not None and not line[span.end :].strip(" \t.-'\u2019") else None


def _merge(spans: list[Span]) -> list[Span]:
    """One span per place: overlapping spans of one type join; of two types the better one stays."""
    order = {kind: number for number, kind in enumerate(ENTITY_TYPES)}
    kept: list[Span] = []
    for span in sorted(spans, key=lambda s: (-s.score, order[s.type], s.start)):
        hits = [
            i for i, other in enumerate(kept) if span.start < other.end and other.start < span.end
        ]
        if not hits:
            kept.append(span)
        elif all(kept[i].type == span.type for i in hits):
            first = kept[hits[0]]
            start = min([span.start, *(kept[i].start for i in hits)])
            end = max([span.end, *(kept[i].end for i in hits)])
            kept = [k for i, k in enumerate(kept) if i not in hits]
            kept.append(Span(start, end, first.type, first.score, first.detector))
    return sorted(kept, key=lambda s: (s.start, s.end))
