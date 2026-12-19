"""One scorer for every invented redaction set (dev, held-out, fresh and the blind sets).

`score_set` runs the real pipeline on the documents of a set with the detectors it is given:
write the PDF, `index`, split into units, detect, resolve, replace, and then count per distinct
value how many the replaced texts still hold completely or in part (`measure`), which strings to
keep survive, and which replaced values were no gold value. The caller points
`ANALYZE_DOCUMENT_AXI_HOME` at a scratch store. Baseline, after-numbers and the blind result all
come from this code, so they can be compared.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.redact.apply import redact_artifacts, strings_of
from analyze_document_axi.redact.leak import measure
from analyze_document_axi.redact.resolve import resolve
from analyze_document_axi.redact.types import Detector, Span, Unit
from analyze_document_axi.redact.units import units_of
from redaction_fixtures import Fixture, dev_fixtures, fixture_pdf, gold_values
from redaction_fixtures_fresh import fresh_fixtures
from redaction_fixtures_heldout import heldout_fixtures
from redaction_fixtures_lines import line_fixture_pdf, load_fixtures, load_how

DATA = Path(__file__).parent / "data"
BLIND_FILE = DATA / "redaction_blind.json"
RESULT_FILE = DATA / "redaction_blind_result.json"
BLIND2_FILES = (DATA / "redaction_blind2_id.json", DATA / "redaction_blind2_en.json")
RESULT2_FILE = DATA / "redaction_blind2_result.json"
BLIND_SETS = ("blind", "blind2")
WITH_EXTRAS = ("dev", "heldout")  # their PDFs also carry metadata, a link and an attachment


@dataclass(frozen=True)
class Miss:
    document: str
    labelled: bool
    type: str
    value: str
    kind: Literal["complete", "partial"]


@dataclass(frozen=True)
class SetScore:
    name: str
    labelled: tuple[int, int, int]  # complete, partial, values
    unlabelled: tuple[int, int, int]
    keep: tuple[int, int]  # kept, total
    extra: int
    entities: int
    misses: tuple[Miss, ...]
    lost: tuple[tuple[str, str], ...]  # document, keep string
    extras: tuple[tuple[str, str, str], ...]  # document, type, value


def blind_files(name: str) -> tuple[Path, ...]:
    """The fixture files of a blind set (read from this module at call time)."""
    if name == "blind":
        return (BLIND_FILE,)
    if name == "blind2":
        return tuple(BLIND2_FILES)
    raise ValueError(f"{name!r} is no blind set")


def result_file(name: str) -> Path:
    """The file that records the one scoring of a blind set."""
    if name == "blind":
        return RESULT_FILE
    if name == "blind2":
        return RESULT2_FILE
    raise ValueError(f"{name!r} is no blind set")


def how_of(name: str) -> dict[tuple[str, str, str], str]:
    """(document, type, value) -> how it is introduced, over the files of a blind set."""
    found: dict[tuple[str, str, str], str] = {}
    for path in blind_files(name):
        found.update(load_how(path))
    return found


def set_names() -> list[str]:
    """dev, heldout and fresh; blind while its file exists; blind2 while both of its files do."""
    return [
        "dev",
        "heldout",
        "fresh",
        *(name for name in BLIND_SETS if all(path.exists() for path in blind_files(name))),
    ]


def fixtures_of(name: str) -> list[Fixture]:
    if name == "dev":
        return dev_fixtures()
    if name == "heldout":
        return heldout_fixtures()
    if name == "fresh":
        return fresh_fixtures()
    if name in BLIND_SETS:
        return [fixture for path in blind_files(name) for fixture in load_fixtures(path)]
    raise ValueError(f"unknown set {name!r}")


def _collapsed(text: str) -> str:
    return " ".join(text.split())


def _spans(units: Sequence[Unit], detectors: Sequence[Detector]) -> list[list[Span]]:
    """The spans of every detector joined per unit, in the order of the detectors."""
    joined: list[list[Span]] = [[] for _ in units]
    for detector in detectors:
        for target, found in zip(joined, detector.detect(units), strict=True):
            target.extend(found)
    return joined


def score_set(name: str, detectors: Sequence[Detector], folder: Path) -> SetScore:
    labelled = [0, 0, 0]
    unlabelled = [0, 0, 0]
    kept = total = extra = entity_count = 0
    misses: list[Miss] = []
    lost: list[tuple[str, str]] = []
    extras: list[tuple[str, str, str]] = []
    for fixture in fixtures_of(name):
        pdf_folder = folder / name
        pdf = (
            fixture_pdf(pdf_folder, fixture)
            if name in WITH_EXTRAS
            else line_fixture_pdf(pdf_folder, fixture)
        )
        job, _, _ = index_pdf(pdf)
        blocks, sections = job.blocks(), job.sections()
        units = units_of(blocks, sections)
        entities = resolve(units, _spans(units, detectors))
        new_blocks, new_sections = redact_artifacts(blocks, sections, entities)
        texts = list(strings_of(new_blocks, new_sections))
        for flag, tally in ((True, labelled), (False, unlabelled)):
            held = {(g.type, g.value) for g in fixture.gold if g.labelled == flag}
            for pair in (p for p in gold_values(fixture) if p in held):
                result = measure(texts, [pair], fixture.public_words)
                tally[0] += result.complete
                tally[1] += result.partial
                tally[2] += 1
                if result.complete or result.partial:
                    kind = "complete" if result.complete else "partial"
                    misses.append(Miss(fixture.name, flag, pair[0], pair[1], kind))
        haystack = _collapsed(" ".join(texts))
        for piece in fixture.keep:
            total += 1
            if _collapsed(piece) in haystack:
                kept += 1
            else:
                lost.append((fixture.name, piece))
        gold = [_collapsed(g.value).casefold() for g in fixture.gold]
        for entity in entities:
            value = _collapsed(entity.value).casefold()
            if not any(value in g or g in value for g in gold):
                extra += 1
                extras.append((fixture.name, entity.type, entity.value))
        entity_count += len(entities)
    return SetScore(
        name=name,
        labelled=(labelled[0], labelled[1], labelled[2]),
        unlabelled=(unlabelled[0], unlabelled[1], unlabelled[2]),
        keep=(kept, total),
        extra=extra,
        entities=entity_count,
        misses=tuple(misses),
        lost=tuple(lost),
        extras=tuple(extras),
    )


def table(rows: Sequence[tuple[str, SetScore]]) -> str:
    """One row per arm and set under the header `arm set lab unl keep extra ents`."""
    lines = ["arm set lab unl keep extra ents"]
    for arm, score in rows:
        lab = f"{score.labelled[0]}/{score.labelled[1]} of {score.labelled[2]}"
        unl = f"{score.unlabelled[0]}/{score.unlabelled[1]} of {score.unlabelled[2]}"
        kept = f"{score.keep[0]}/{score.keep[1]}"
        lines.append(
            f"{arm:14}{score.name:9}{lab:>15}{unl:>15}{kept:>9}{score.extra:>7}{score.entities:>6}"
        )
    return "\n".join(lines)
