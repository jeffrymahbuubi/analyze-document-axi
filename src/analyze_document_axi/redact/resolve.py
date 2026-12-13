"""From the spans of the detectors to the entities of a document (design D6, D7, D8).

Spans under `MIN_SCORE` are dropped and overlapping spans of a unit merge. A value is one entity
whatever its spelling (`leak.normalize`), has one type and one placeholder `<TYPE_n>` numbered per
type by first appearance. A value of at least `MIN_PROPAGATE` letters or digits is then searched in
every unit (`leak.find`), so a name found once by its label is replaced everywhere. A place that
spans a line break becomes one occurrence per line. Occurrences of one unit never overlap.
Standard library and `redact` modules only.
"""

import re
from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass, field

from analyze_document_axi.redact.leak import find, normalize
from analyze_document_axi.redact.types import (
    ENTITY_TYPES,
    MIN_PROPAGATE,
    MIN_SCORE,
    Entity,
    EntityType,
    Occurrence,
    Span,
    Unit,
)

_TYPE_ORDER = {kind: number for number, kind in enumerate(ENTITY_TYPES)}
_LINE = re.compile(r"[^\n]+")


@dataclass
class _Cluster:
    """Overlapping spans of one unit, merged into their union."""

    unit: int
    start: int
    end: int
    type: EntityType
    score: float
    detectors: set[str]


@dataclass
class _Group:
    """Every cluster that holds one value (one normalized key), whatever its type."""

    clusters: list[_Cluster] = field(default_factory=list[_Cluster])
    type: EntityType = "ID"
    value: str = ""
    score: float = 0.0
    detectors: set[str] = field(default_factory=set[str])


@dataclass(frozen=True)
class _Piece:
    """One line of a place where a value stands."""

    unit: int
    start: int
    end: int
    key: str
    direct: bool  # found by a detector, not by the search for a known value


def resolve(units: Sequence[Unit], spans: Sequence[Sequence[Span]]) -> list[Entity]:
    """The entities of a document in order of first appearance, numbered per type."""
    groups = _groups(units, spans)
    pieces = _direct_pieces(units, groups) + _propagated_pieces(units, groups)
    kept = _without_overlaps(pieces)
    by_key: dict[str, list[_Piece]] = {}
    for piece in kept:
        by_key.setdefault(piece.key, []).append(piece)
    first = {key: (found[0].unit, found[0].start) for key, found in by_key.items()}
    entities: list[Entity] = []
    counts: dict[str, int] = {}
    for key in sorted(first, key=lambda k: first[k]):
        group = groups[key]
        counts[group.type] = counts.get(group.type, 0) + 1
        places = [
            Occurrence(units[p.unit].kind, units[p.unit].index, units[p.unit].cell, p.start, p.end)
            for p in by_key[key]
        ]
        entities.append(
            Entity(
                placeholder=f"<{group.type}_{counts[group.type]}>",
                type=group.type,
                value=group.value,
                detectors=sorted(group.detectors),
                score=group.score,
                occurrences=places,
            )
        )
    return entities


def _groups(units: Sequence[Unit], spans: Sequence[Sequence[Span]]) -> dict[str, _Group]:
    """Clusters per value key, in order of first appearance; each group gets its one type."""
    groups: dict[str, _Group] = {}
    for number, (unit, found) in enumerate(zip(units, spans, strict=True)):
        for cluster in _clusters(number, len(unit.text), found):
            value = " ".join(unit.text[cluster.start : cluster.end].split())
            if not any(char.isalnum() for char in value):
                continue
            group = groups.setdefault(normalize(value, "ID"), _Group())
            group.clusters.append(cluster)
            group.detectors |= cluster.detectors
    for group in groups.values():
        best = max(group.clusters, key=lambda c: (c.score, -_TYPE_ORDER[c.type]))
        group.type = best.type
        group.score = best.score
        first = next(c for c in group.clusters if c.type == best.type)
        group.value = " ".join(units[first.unit].text[first.start : first.end].split())
    return groups


def _clusters(unit: int, size: int, found: Sequence[Span]) -> list[_Cluster]:
    """The spans of a unit at or above `MIN_SCORE`, overlapping ones merged into one."""
    usable = sorted(
        (s for s in found if s.score >= MIN_SCORE and 0 <= s.start < s.end <= size),
        key=lambda s: (s.start, s.end),
    )
    merged: list[list[Span]] = []
    reach = -1
    for span in usable:
        if merged and span.start < reach:
            merged[-1].append(span)
            reach = max(reach, span.end)
        else:
            merged.append([span])
            reach = span.end
    clusters: list[_Cluster] = []
    for group in merged:
        best = max(group, key=lambda s: (s.score, -_TYPE_ORDER[s.type]))
        clusters.append(
            _Cluster(
                unit=unit,
                start=min(s.start for s in group),
                end=max(s.end for s in group),
                type=best.type,
                score=best.score,
                detectors={s.detector for s in group},
            )
        )
    return clusters


def _direct_pieces(units: Sequence[Unit], groups: dict[str, _Group]) -> list[_Piece]:
    return [
        _Piece(cluster.unit, start, end, key, True)
        for key, group in groups.items()
        for cluster in group.clusters
        for start, end in _lines(units[cluster.unit].text, cluster.start, cluster.end)
    ]


def _propagated_pieces(units: Sequence[Unit], groups: dict[str, _Group]) -> list[_Piece]:
    pieces: list[_Piece] = []
    for key, group in groups.items():
        if sum(char.isalnum() for char in group.value) < MIN_PROPAGATE:
            continue
        for number, unit in enumerate(units):
            for hit_start, hit_end in find(unit.text, group.value, group.type):
                for start, end in _lines(unit.text, hit_start, hit_end):
                    pieces.append(_Piece(number, start, end, key, False))
    return pieces


def _lines(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """The non-blank lines of `text[start:end]` as offsets into `text`, white space trimmed."""
    out: list[tuple[int, int]] = []
    for line in _LINE.finditer(text, start, end):
        piece = line.group()
        lead = len(piece) - len(piece.lstrip())
        if lead < len(piece):
            out.append((line.start() + lead, line.start() + len(piece.rstrip())))
    return out


def _without_overlaps(pieces: list[_Piece]) -> list[_Piece]:
    """Keep the longest piece where two overlap (a detected one before a searched one on a tie);
    the result is sorted by unit, then start."""
    ordered = sorted(pieces, key=lambda p: (-(p.end - p.start), not p.direct, p.unit, p.start))
    taken: dict[int, list[tuple[int, int]]] = {}
    kept: list[_Piece] = []
    for piece in ordered:
        spans = taken.setdefault(piece.unit, [])
        at = bisect_left(spans, (piece.start, piece.end))
        if at > 0 and spans[at - 1][1] > piece.start:
            continue
        if at < len(spans) and spans[at][0] < piece.end:
            continue
        spans.insert(at, (piece.start, piece.end))
        kept.append(piece)
    return sorted(kept, key=lambda p: (p.unit, p.start))
