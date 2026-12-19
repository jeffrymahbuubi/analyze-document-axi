"""Shared types of the redaction package (standard library only)."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol, get_args

REDACTION_SCHEMA = "analyze-document-axi/redaction/v1"
EntityType = Literal[
    "PERSON",
    "ADDRESS",
    "BIRTH",
    "NIK",
    "KK",
    "NIP",
    "NPWP",
    "PASSPORT",
    "ACCOUNT",
    "CARD",
    "IBAN",
    "PHONE",
    "EMAIL",
    "ID",
]
ENTITY_TYPES: tuple[EntityType, ...] = get_args(EntityType)
TEXT_TYPES: frozenset[EntityType] = frozenset({"PERSON", "ADDRESS", "BIRTH"})  # others: code types
MIN_SCORE = 0.5
MIN_PROPAGATE = 4  # letters or digits a value needs to be replaced elsewhere

Place = Literal["block", "cell", "section"]


@dataclass(frozen=True)
class Unit:
    """One text to search: a block, a table cell or a section title."""

    kind: Place
    index: int  # block index (block, cell) or section index
    cell: int  # index into block["table"]["cells"]; -1 unless kind == "cell"
    text: str
    context: str = ""  # column name of a cell
    beside: tuple[str, ...] = ()  # block: per line the label line beside or above it, else ""
    columns: tuple[str, ...] = ()  # block that is a row of a text table: a heading per cell
    stacked: tuple[bool, ...] = ()  # block: per line, a field row stands right above or below


@dataclass(frozen=True)
class Span:
    """A detected value; `start` and `end` are offsets into `Unit.text`, end exclusive."""

    start: int
    end: int
    type: EntityType
    score: float
    detector: str  # "rules" or "model"


class Detector(Protocol):
    name: str  # "rules" or "model"
    pin: dict[str, str] | None  # model repo and sha; None for rules

    def detect(self, units: Sequence[Unit]) -> list[list[Span]]:
        """One list of spans per unit."""
        ...


@dataclass(frozen=True)
class Occurrence:
    """Where a value was found; same meaning of the fields as in `Unit` and `Span`."""

    kind: Place
    index: int
    cell: int
    start: int
    end: int


@dataclass
class Entity:
    """One distinct value of a document and every place it occurs."""

    placeholder: str  # "<PERSON_1>"
    type: EntityType
    value: str  # as first seen, white space collapsed
    detectors: list[str]  # sorted, unique
    score: float
    occurrences: list[Occurrence]
