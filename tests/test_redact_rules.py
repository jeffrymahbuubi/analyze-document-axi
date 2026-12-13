"""The rule detector on the invented fixtures (add-redaction, U2).

Every labelled gold value is found as a span of the right type, no span touches a string to keep,
and a run without a gold value gives no span (design acceptance A1, A5 and the false-positive rate).
"""

import itertools
import subprocess
import sys
from pathlib import Path

import pytest

from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.redact.rules import RulesDetector
from analyze_document_axi.redact.types import MIN_SCORE, Detector, Span, Unit
from redaction_fixtures import Fixture, Gold, dev_fixtures, fixture_pdf

FIXTURES = dev_fixtures()
IDS = [f.name for f in FIXTURES]
LABELLED = [(f.name, g) for f in FIXTURES for g in f.gold if g.labelled]
DETECTOR = RulesDetector()


def strong(spans: list[Span]) -> list[Span]:
    return [s for s in spans if s.score >= MIN_SCORE]


def run_units(fixture: Fixture) -> list[tuple[Unit, list[Gold]]]:
    """One unit per drawn run, with the column header as context for a table cell."""
    heads = {
        run.x: run.text
        for page in fixture.pages
        for run in page
        if fixture.kind == "statement" and run.font == "hebo" and run.size == 8
    }
    units: list[tuple[Unit, list[Gold]]] = []
    for number, page in enumerate(fixture.pages, 1):
        for run in page:
            is_cell = fixture.kind == "statement" and run.size == 8 and run.y > 90 and run.y < 220
            context = heads.get(run.x, "") if is_cell else ""
            gold = [g for g in fixture.gold if g.page == number and g.run == run.text]
            unit = Unit("cell" if is_cell else "block", 0, 0 if is_cell else -1, run.text, context)
            units.append((unit, gold))
    return units


def block_units(fixture: Fixture, home: Path, tmp_path: Path) -> list[Unit]:
    """The units of the indexed fixture: every non-table block, every table cell."""
    job, _, _ = index_pdf(fixture_pdf(tmp_path, fixture))
    units: list[Unit] = []
    for index, block in enumerate(job.blocks()):
        table = block["table"]
        if table is None:
            units.append(Unit("block", index, -1, block["text"]))
            continue
        for number, cell in enumerate(table["cells"]):
            head = table["columns"][cell["col"]] if cell["row"] > 0 else ""
            units.append(Unit("cell", index, number, cell["text"], head))
    return units


def test_detector_has_the_frozen_attributes() -> None:
    detector: Detector = DETECTOR
    assert (detector.name, detector.pin) == ("rules", None)
    assert DETECTOR.detect([]) == []


def test_one_list_of_spans_per_unit_all_from_the_rules() -> None:
    units = [
        Unit("block", 0, -1, "NIK: 3273014509950003"),
        Unit("block", 1, -1, "nothing here"),
        Unit("section", 0, -1, "Rekening Koran"),
    ]
    result = DETECTOR.detect(units)
    assert [len(spans) for spans in result] == [1, 0, 0]
    assert {s.detector for spans in result for s in spans} == {"rules"}


@pytest.mark.parametrize(("name", "gold"), LABELLED, ids=[f"{n}-{g.type}" for n, g in LABELLED])
def test_labelled_value_is_found_on_its_run(name: str, gold: Gold) -> None:
    kind = "cell" if gold.context else "block"
    unit = Unit(kind, 0, 0 if gold.context else -1, gold.run, gold.context)
    (spans,) = DETECTOR.detect([unit])
    where = gold.run.index(gold.value)
    hits = [s for s in strong(spans) if s.start <= where and where + len(gold.value) <= s.end]
    assert [s.type for s in hits] == [gold.type], (name, gold.type)


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_labelled_values_are_found_in_the_indexed_blocks(
    fixture: Fixture, home: Path, tmp_path: Path
) -> None:
    """Page 1 of a statement is one block of `label: value` lines; the rules must split it."""
    units = block_units(fixture, home, tmp_path)
    found = {(s.type, u.text[s.start : s.end]) for u in units for s in strong(spans_of(u))}
    labelled = {(g.type, g.value) for g in fixture.gold if g.labelled}
    assert labelled <= found
    assert len(labelled) == (10 if fixture.kind == "statement" else 7)


def spans_of(unit: Unit) -> list[Span]:
    return DETECTOR.detect([unit])[0]


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_no_span_outside_a_gold_value(fixture: Fixture, home: Path, tmp_path: Path) -> None:
    """False positives: amounts, dates, labels, bank and merchant names are never spans."""
    values = [g.value for g in fixture.gold]
    for unit in block_units(fixture, home, tmp_path):
        for span in strong(spans_of(unit)):
            text = unit.text[span.start : span.end]
            assert any(text in value or value in text for value in values), span.type


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_a_run_without_a_gold_value_gives_no_span(fixture: Fixture) -> None:
    for unit, gold in run_units(fixture):
        if not gold:
            assert strong(spans_of(unit)) == [], unit.text


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_strings_to_keep_survive_the_replacement(
    fixture: Fixture, home: Path, tmp_path: Path
) -> None:
    redacted: list[str] = []
    for unit in block_units(fixture, home, tmp_path):
        text = unit.text
        for span in sorted(strong(spans_of(unit)), key=lambda s: -s.start):
            text = text[: span.start] + "<X>" + text[span.end :]
        redacted.append(" ".join(text.split()))
    for piece in fixture.keep:
        needle = " ".join(piece.split())
        assert any(needle in text for text in redacted), needle


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_unlabelled_values_need_the_model(fixture: Fixture) -> None:
    """A name without a label and an address without a label or street word stay unfound."""
    for unit, gold in run_units(fixture):
        for item in (g for g in gold if not g.labelled):
            texts = [unit.text[s.start : s.end] for s in strong(spans_of(unit))]
            assert not any(item.value in text for text in texts), item.type


def test_money_column_cell_is_kept() -> None:
    unit = Unit("cell", 0, 0, "1250000000", "Saldo")
    assert spans_of(unit) == []
    assert spans_of(Unit("cell", 0, 0, "3273014509950003", "Kredit")) == []


def test_amounts_dates_and_labels_are_kept() -> None:
    row = ["05/12/2026", "Biaya administrasi", "1.250.000,00"]
    for cell in row:
        assert spans_of(Unit("cell", 0, 0, cell, "Keterangan")) == []
    assert spans_of(Unit("block", 0, -1, "Nasabah:")) == []
    assert spans_of(Unit("block", 0, -1, "Periode: 01-31 Desember 2026")) == []


def test_account_column_cell_and_name_column_cell() -> None:
    (spans,) = DETECTOR.detect([Unit("cell", 0, 0, "1234567890", "No. Rekening Tujuan")])
    assert [(s.type, s.start, s.end) for s in spans] == [("ACCOUNT", 0, 10)]
    (spans,) = DETECTOR.detect([Unit("cell", 0, 0, "BUDI CONTOH", "Nama")])
    assert [(s.type, s.start, s.end) for s in spans] == [("PERSON", 0, 11)]


def test_one_value_found_twice_is_one_span() -> None:
    text = "NPWP: 01.234.567.4-901.000"
    (spans,) = DETECTOR.detect([Unit("block", 0, -1, text)])
    assert [(s.type, text[s.start : s.end]) for s in spans] == [("NPWP", "01.234.567.4-901.000")]
    assert spans[0].score == pytest.approx(0.9)


def test_overlapping_spans_of_two_types_keep_the_better_one() -> None:
    text = "Telp: 0812-3456-7890"  # a phone label and a phone pattern: one span, the better score
    (spans,) = DETECTOR.detect([Unit("block", 0, -1, text)])
    assert [(s.type, s.score) for s in spans] == [("PHONE", 0.85)]
    text = "Rekening 3273014509950003"  # an account label over a valid NIK: the label's 0.85 wins
    (spans,) = DETECTOR.detect([Unit("block", 0, -1, text)])
    assert [(s.type, text[s.start : s.end]) for s in spans] == [("ACCOUNT", "3273014509950003")]


def test_street_line_inside_a_labelled_address_is_one_span() -> None:
    text = "Alamat: Jl. Melati No. 12\nKel. Harapan"
    (spans,) = DETECTOR.detect([Unit("block", 0, -1, text)])
    assert [(s.type, text[s.start : s.end]) for s in spans] == [
        ("ADDRESS", "Jl. Melati No. 12\nKel. Harapan")
    ]
    assert spans[0].score == pytest.approx(0.85)


def test_spans_are_sorted_and_never_overlap() -> None:
    text = "Nasabah: Budi Contoh\nHP 0812-3456-7890 mail budi@example.com Jl. Melati 3"
    (spans,) = DETECTOR.detect([Unit("block", 0, -1, text)])
    assert spans == sorted(spans, key=lambda s: (s.start, s.end))
    assert all(a.end <= b.start for a, b in itertools.pairwise(spans))


def test_importing_the_rules_loads_neither_pymupdf_nor_torch() -> None:
    code = (
        "import sys; import analyze_document_axi.redact.rules; "
        "bad = [m for m in ('pymupdf', 'fitz', 'torch', 'transformers') if m in sys.modules]; "
        "sys.exit(1 if bad else 0)"
    )
    result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, check=False)  # noqa: S603
    assert result.returncode == 0, result.stderr.decode()
