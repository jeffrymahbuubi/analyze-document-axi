"""`redact/pdf_out.py`: the plan, the written file and its check (add-redaction U5, D14, D15).

The four dev fixtures run through index, rules and resolve; `write_redacted_pdf` then writes the
PDF. A fake in place of `reader.redact_pdf` that only copies the file makes the check fail.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from analyze_document_axi.contracts import CliError
from analyze_document_axi.pdf import reader
from analyze_document_axi.pdf.reader import RedactStats, RedactTarget
from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.redact.leak import measure
from analyze_document_axi.redact.pdf_out import write_redacted_pdf
from analyze_document_axi.redact.resolve import resolve
from analyze_document_axi.redact.rules import RulesDetector
from analyze_document_axi.redact.types import Entity, EntityType
from analyze_document_axi.redact.units import units_of
from analyze_document_axi.store import Job
from helpers import Picture, Text, make_pdf
from redaction_fixtures import Fixture, dev_fixtures, fixture_pdf, gold_values

FIXTURES = dev_fixtures()
IDS = [f.name for f in FIXTURES]


def _entities(fixture: Fixture, folder: Path) -> tuple[Path, Job, list[Entity]]:
    source = fixture_pdf(folder, fixture)
    job, _, _ = index_pdf(source)
    units = units_of(job.blocks(), job.sections())
    return source, job, resolve(units, RulesDetector().detect(units))


def _write(fixture: Fixture, folder: Path) -> tuple[Path, list[Entity], dict[str, Any]]:
    source, job, entities = _entities(fixture, folder)
    fields = write_redacted_pdf(source, folder / "out.pdf", job.pages(), job.blocks(), entities)
    return folder / "out.pdf", entities, fields


def _text(path: Path) -> str:
    with pymupdf.open(path) as doc:
        return "\n".join(str(page.get_text()) for page in doc)


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_the_check_passes_without_a_fallback_box(
    fixture: Fixture, home: Path, tmp_path: Path
) -> None:
    out, entities, fields = _write(fixture, tmp_path)
    assert out.is_file()
    assert fields["fallback_boxes"] == 0
    assert fields["boxes"] >= len(entities)
    assert fields["verify"] == (
        f"0 of {len(entities)} values found in the text layer, metadata and objects of the file"
    )
    assert fields["removed"] == (
        "metadata 2, bookmarks 1, links 1, annotations 1, form fields 0, embedded files 1"
    )
    assert fields["images_not_inspected"] == 0
    assert fields["pages"] == len(fixture.pages)
    assert list(fields) == [
        "pages",
        "boxes",
        "fallback_boxes",
        "removed",
        "images_not_inspected",
        "verify",
    ]


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_labelled_values_are_gone_and_the_rest_of_the_text_stays(
    fixture: Fixture, home: Path, tmp_path: Path
) -> None:
    out, _, _ = _write(fixture, tmp_path)
    text = _text(out)
    labelled: list[tuple[EntityType, str]] = [(g.type, g.value) for g in fixture.gold if g.labelled]
    leaks = measure([text], labelled, fixture.public_words)
    assert (leaks.complete, leaks.partial) == (0, 0)
    squeezed = " ".join(text.split())
    kept = [piece for piece in fixture.keep if " ".join(piece.split()) in squeezed]
    assert len(kept) / len(fixture.keep) >= 0.97


@pytest.mark.parametrize("fixture", FIXTURES[:2], ids=IDS[:2])
def test_amounts_and_dates_stay_in_the_pdf(fixture: Fixture, home: Path, tmp_path: Path) -> None:
    out, _, _ = _write(fixture, tmp_path)
    text = _text(out)
    for needle in ("Debit", "Kredit" if fixture.lang == "id" else "Credit"):
        assert needle in text
    assert ("45.000,00" if fixture.lang == "id" else "64.90") in text


def test_a_failed_check_deletes_the_file_and_names_no_value(home: Path, tmp_path: Path) -> None:
    fixture = FIXTURES[0]
    source, job, entities = _entities(fixture, tmp_path)

    def copy_only(
        source: Path, out: Path, targets: Sequence[RedactTarget], terms: Sequence[str]
    ) -> RedactStats:
        shutil.copyfile(source, out)  # nothing is redacted: every value still stands
        return RedactStats(2, 0, 0, 0, 0, 0, 0, 0, 0)

    out = tmp_path / "out.pdf"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(reader, "redact_pdf", copy_only)
        with pytest.raises(CliError) as error:
            write_redacted_pdf(source, out, job.pages(), job.blocks(), entities)
    assert not out.exists()
    assert error.value.code == 1
    shown = " ".join([error.value.message, *error.value.help])
    assert all(value not in shown for _, value in gold_values(fixture))
    assert "values still in its text layer" in shown and "deleted" in shown


def test_images_are_counted_as_not_inspected(home: Path, tmp_path: Path) -> None:
    runs = [Text(60, 100, "Nasabah: Budi Contoh"), Text(60, 124, "Saldo akhir tercatat")]
    pictures = [[Picture(60, 200, 100, 240, 100), Picture(120, 200, 160, 240, 200)]]
    source = make_pdf(tmp_path / "in.pdf", [runs], images=pictures)
    job, _, _ = index_pdf(source)
    units = units_of(job.blocks(), job.sections())
    entities = resolve(units, RulesDetector().detect(units))
    assert [e.value for e in entities] == ["Budi Contoh"]
    fields = write_redacted_pdf(source, tmp_path / "out.pdf", job.pages(), job.blocks(), entities)
    assert fields["images_not_inspected"] == 2
    assert fields["boxes"] == 1 and "Budi" not in _text(tmp_path / "out.pdf")


def test_a_document_without_values_still_gives_a_clean_copy(home: Path, tmp_path: Path) -> None:
    source = make_pdf(tmp_path / "in.pdf", [[Text(60, 100, "Tidak ada data pribadi di sini")]])
    job, _, _ = index_pdf(source)
    fields = write_redacted_pdf(source, tmp_path / "out.pdf", job.pages(), job.blocks(), [])
    assert fields["verify"].startswith("0 of 0 values")
    assert fields["boxes"] == 0 and "Tidak ada data" in _text(tmp_path / "out.pdf")
