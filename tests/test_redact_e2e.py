"""Redaction end to end on eight invented documents (add-redaction U5, design A1 to A9).

The four dev fixtures and the four held-out fixtures run through the real commands: `index`,
`redact <job> --pdf-out`, `search` and `export` on the redacted job. The leak is measured on the
redacted job, on the files of its export pack and on the text of the redacted PDF. Only the values
with a label, a title, a column, a checksum or a pattern must be gone; the others are reported.
The held-out checks are not tuned to the rules: a miss is fixed there, not here.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import contextlib
import io
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf
import pytest
import toon_format

import test_redaction_fixtures as dev_checks
from analyze_document_axi import cli
from analyze_document_axi.contracts import read_json
from analyze_document_axi.pdf import reader
from analyze_document_axi.pdf.reader import RedactStats, RedactTarget, probe_pdf
from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.redact.leak import Leaks, measure
from analyze_document_axi.store import Job, open_job
from helpers import Picture, Text, make_pdf, run_cli
from redaction_fixtures import Fixture, dev_fixtures, fixture_pdf, gold_values
from redaction_fixtures_heldout import heldout_fixtures

DEV = dev_fixtures()
HELDOUT = heldout_fixtures()
FIXTURES = [*DEV, *HELDOUT]
IDS = [f.name for f in FIXTURES]
SETS = {"dev": DEV, "heldout": HELDOUT}
MONEY = {"debit", "kredit", "credit", "saldo", "balance", "jumlah", "amount", "nominal", "nilai"}
AMOUNT = re.compile(r"^(?:Rp\s?)?-?\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?$")
HELDOUT_PARTIAL_LIMIT = 2  # A2: partial leaks of the 34 labelled values of the held-out set
SURFACES = ("job", "pack", "pdf")


def labelled(fixture: Fixture) -> list[tuple[Any, str]]:
    held = {(g.type, g.value) for g in fixture.gold if g.labelled}
    return [pair for pair in gold_values(fixture) if pair in held]


def unlabelled(fixture: Fixture) -> list[tuple[Any, str]]:
    held = {(g.type, g.value) for g in fixture.gold if not g.labelled}
    return [pair for pair in gold_values(fixture) if pair in held]


def squeeze(text: str) -> str:
    return " ".join(text.split())


def strings(value: object) -> Iterator[str]:
    """Every string of a parsed JSON artifact."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():  # pyright: ignore[reportUnknownVariableType]
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:  # pyright: ignore[reportUnknownVariableType]
            yield from strings(item)


def cli_run(argv: list[str]) -> tuple[int, Any]:
    """Run the CLI in process, outside a test function (stdout and stderr are swallowed)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.run(argv)
    return code, toon_format.loads(out.getvalue().strip())


@dataclass
class Run:
    fixture: Fixture
    source: Job
    redacted: Job
    data: dict[str, Any]  # the output of `redact`
    pdf: Path
    pdf_text: str
    job_texts: list[str]
    pack_texts: list[str]
    searched: int  # labelled values that a search of the redacted job still finds

    def texts(self, surface: str) -> list[str]:
        return {"job": self.job_texts, "pack": self.pack_texts, "pdf": [self.pdf_text]}[surface]


def run_fixture(fixture: Fixture, folder: Path) -> Run:
    source, _, _ = index_pdf(fixture_pdf(folder / "pdf", fixture))
    pdf = folder / f"{fixture.name}-redacted.pdf"
    code, data = cli_run(["redact", source.id, "--pdf-out", str(pdf)])
    assert code == 0, data
    redacted = open_job(data["redacted_job"])
    job_texts = [s for f in sorted(redacted.dir.rglob("*.json")) for s in strings(read_json(f))]
    pack = folder / f"{fixture.name}-pack"
    assert cli_run(["export", redacted.id, "--out", str(pack)])[0] == 0
    pack_texts = [p.read_text(encoding="utf-8") for p in sorted(pack.rglob("*")) if p.is_file()]
    with pymupdf.open(pdf) as doc:
        pdf_text = "\n".join(str(page.get_text()) for page in doc)
    searched = 0
    for _, value in labelled(fixture):
        code, found = cli_run(["search", redacted.id, value])
        assert code == 0
        searched += "hits" in found
    return Run(fixture, source, redacted, data, pdf, pdf_text, job_texts, pack_texts, searched)


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[list[Run]]:
    folder = tmp_path_factory.mktemp("e2e")
    patch = pytest.MonkeyPatch()
    patch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(folder / "home"))
    try:
        yield [run_fixture(f, folder) for f in FIXTURES]
    finally:
        patch.undo()


def by_set(runs: list[Run], name: str) -> list[Run]:
    return [r for r in runs if r.fixture in SETS[name]]


def leaks_of(run: Run, surface: str, values: Sequence[tuple[Any, str]]) -> Leaks:
    return measure(run.texts(surface), values, run.fixture.public_words)


def keep_share(runs: list[Run], surface: str) -> float:
    kept = total = 0
    for run in runs:
        text = squeeze("\n".join(run.texts(surface)))
        kept += sum(squeeze(piece) in text for piece in run.fixture.keep)
        total += len(run.fixture.keep)
    return kept / total


# --- the held-out set is built like the dev set (tasks 7.3) -------------------------------------


@pytest.mark.parametrize("fixture", HELDOUT, ids=[f.name for f in HELDOUT])
def test_heldout_gold_composition_and_runs(fixture: Fixture) -> None:
    dev_checks.test_gold_composition_per_document(fixture)
    dev_checks.test_every_value_is_inside_a_run_of_its_page(fixture)
    dev_checks.test_keep_strings_stand_on_the_pages_and_no_value_touches_them(fixture)
    dev_checks.test_values_share_no_word_and_no_digit_run(fixture)


def test_heldout_counts_and_wordings() -> None:
    assert [len(gold_values(f)) for f in HELDOUT] == [11, 11, 9, 9]
    assert [sum(g.labelled for g in f.gold) for f in HELDOUT] == [10, 10, 7, 7]
    assert [f.name for f in HELDOUT] == [
        "heldout-statement-id",
        "heldout-statement-en",
        "heldout-letter-id",
        "heldout-letter-en",
    ]
    assert all(len(f.keep) >= 20 for f in HELDOUT)
    dev_runs = {g.run for f in DEV for g in f.gold}
    assert not dev_runs & {g.run for f in HELDOUT for g in f.gold}  # no run is a dev run
    assert not {v for f in DEV for _, v in gold_values(f)} & {
        v for f in HELDOUT for _, v in gold_values(f)
    }


@pytest.mark.parametrize("fixture", HELDOUT, ids=[f.name for f in HELDOUT])
def test_heldout_numbers_have_a_valid_structure(fixture: Fixture) -> None:
    for gold in fixture.gold:
        digits = dev_checks.digits_of(gold.value)
        if gold.type == "CARD":
            assert 13 <= len(digits) <= 19 and dev_checks.luhn_ok(digits)
            assert not dev_checks.nik_structure_ok(digits)
        elif gold.type == "NIK":
            assert dev_checks.nik_structure_ok(digits)
        elif gold.type == "NPWP":
            assert len(digits) == 15 and dev_checks.luhn_ok(digits[:9])
        elif gold.type in ("ACCOUNT", "PHONE", "ID"):
            assert not (13 <= len(digits) <= 19 and dev_checks.luhn_ok(digits))
            assert not dev_checks.nik_structure_ok(digits)


def test_heldout_nik_matches_the_birth_date_of_a_letter() -> None:
    months = {"Juli": 7, "February": 2}
    for fixture in (f for f in HELDOUT if f.kind == "letter"):
        nik = next(g.value for g in fixture.gold if g.type == "NIK")
        birth = next(g.value for g in fixture.gold if g.type == "BIRTH")
        day, month, year = re.findall(r"(\d+) (\w+) (\d{4})", birth)[0]
        digits = re.sub(r"\D", "", nik)
        assert int(digits[6:8]) in (int(day), int(day) + 40)  # a woman's day has 40 added
        assert digits[8:12] == f"{months[month]:02d}{year[2:]}"


@pytest.mark.parametrize("fixture", HELDOUT, ids=[f.name for f in HELDOUT])
def test_heldout_pdf_extras_and_baseline(fixture: Fixture, home: Path, tmp_path: Path) -> None:
    first = fixture_pdf(tmp_path / "one", fixture).read_bytes()
    assert first == fixture_pdf(tmp_path / "two", fixture).read_bytes()
    dev_checks.test_extras_carry_the_holders_name(fixture, tmp_path / "x")
    dev_checks.test_without_extras_the_pdf_is_plain(fixture, tmp_path / "y")
    dev_checks.test_index_keeps_every_value_findable(fixture, home, tmp_path / "z")


@pytest.mark.parametrize("fixture", HELDOUT[:2], ids=[f.name for f in HELDOUT[:2]])
def test_heldout_cell_values_stand_in_their_column(
    fixture: Fixture, home: Path, tmp_path: Path
) -> None:
    dev_checks.test_statement_cell_values_stand_in_their_column(fixture, home, tmp_path)
    assert {g.context for g in fixture.gold if g.context} == (
        {"Keterangan"} if fixture.lang == "id" else {"Description", "To Account No"}
    )


# --- A1 to A9 -----------------------------------------------------------------------------------


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize("index", range(len(FIXTURES)), ids=IDS)
def test_a1_no_labelled_value_stands_complete(runs: list[Run], index: int, surface: str) -> None:
    run = runs[index]
    assert leaks_of(run, surface, labelled(run.fixture)).complete == 0


@pytest.mark.parametrize("surface", SURFACES)
def test_a2_partial_leaks_of_labelled_values(runs: list[Run], surface: str) -> None:
    dev = sum(leaks_of(r, surface, labelled(r.fixture)).partial for r in by_set(runs, "dev"))
    held = sum(leaks_of(r, surface, labelled(r.fixture)).partial for r in by_set(runs, "heldout"))
    assert dev == 0
    assert held <= HELDOUT_PARTIAL_LIMIT


def test_a3_a4_unlabelled_values_are_reported_not_gated(runs: list[Run]) -> None:
    for run in runs:
        found = leaks_of(run, "job", unlabelled(run.fixture))
        assert 0 <= found.complete <= found.values == len(unlabelled(run.fixture))
        assert "names and addresses without a label" in run.data["not_checked"][0]


@pytest.mark.parametrize("name", SETS)
def test_a5_the_text_to_keep_stays(runs: list[Run], name: str) -> None:
    assert keep_share(by_set(runs, name), "job") >= 0.99
    assert keep_share(by_set(runs, name), "pdf") >= 0.97


@pytest.mark.parametrize("index", range(len(FIXTURES)), ids=IDS)
def test_a6_amount_cells_are_unchanged(runs: list[Run], index: int) -> None:
    run = runs[index]
    kept = total = 0
    for old, new in zip(run.source.blocks(), run.redacted.blocks(), strict=True):
        if old["table"] is None or new["table"] is None:
            continue
        for before, after in zip(old["table"]["cells"], new["table"]["cells"], strict=True):
            money = old["table"]["columns"][before["col"]].casefold() in MONEY
            if before["row"] >= old["table"]["header_rows"] and (
                money or AMOUNT.match(before["text"])
            ):
                total += 1
                kept += before["text"] == after["text"]
    assert kept == total == (0 if run.fixture.kind == "letter" else 24)


@pytest.mark.parametrize("name", SETS)
def test_a7_placeholders_per_document(runs: list[Run], name: str) -> None:
    for run in by_set(runs, name):
        assert run.data["entities"] <= 1.5 * len(gold_values(run.fixture))


@pytest.mark.parametrize("index", range(len(FIXTURES)), ids=IDS)
def test_a8_the_redacted_pdf_is_verified_and_clean(runs: list[Run], index: int) -> None:
    run = runs[index]
    pdf = run.data["pdf"]
    assert pdf["verify"] == (
        f"0 of {run.data['entities']} values found in the text layer, metadata and objects "
        "of the file"
    )
    assert pdf["fallback_boxes"] == 0 and pdf["images_not_inspected"] == 0
    assert pdf["removed"] == (
        "metadata 2, bookmarks 1, links 1, annotations 1, form fields 0, embedded files 1"
    )
    holder = next(g.value for g in run.fixture.gold if g.type == "PERSON")
    probe = probe_pdf(
        run.pdf, [re.compile(re.escape(v.encode()), re.I) for _, v in labelled(run.fixture)]
    )
    assert probe.object_hits == 0 and probe.metadata == []
    assert (probe.bookmarks, probe.links, probe.annotations) == (0, 0, 0)
    assert (probe.form_fields, probe.embedded_files) == (0, 0)
    raw = run.pdf.read_bytes()
    assert holder.encode() not in raw and holder.encode("utf-16-be") not in raw


@pytest.mark.parametrize("index", range(len(FIXTURES)), ids=IDS)
def test_a9_search_finds_no_labelled_original(runs: list[Run], index: int) -> None:
    assert runs[index].searched == 0


@pytest.mark.parametrize("index", range(len(FIXTURES)), ids=IDS)
def test_the_output_names_no_value_and_the_map_stays_in_the_source_job(
    runs: list[Run], index: int
) -> None:
    run = runs[index]
    printed = "\n".join(strings(run.data))
    assert all(value not in printed for _, value in gold_values(run.fixture))
    assert Path(run.data["map"]).parent == run.source.dir
    assert not (run.redacted.dir / "redaction.json").exists()


def test_the_source_pdf_is_unchanged_by_the_run(runs: list[Run]) -> None:
    for run in runs:
        source = Path(run.source.manifest()["source"]["path"])
        assert source.read_bytes() == fixture_pdf(source.parent / "again", run.fixture).read_bytes()


# --- the scenarios of the specification ---------------------------------------------------------


def _holder_pdf(folder: Path, leading: float = 24.0) -> Path:
    lines = [
        "Alamat kantor pusat Jakarta",
        "Nasabah: Budi Contoh",
        "Saldo akhir tercatat pada sistem",
    ]
    runs = [Text(60, 100 + leading * n, line) for n, line in enumerate(lines)]
    return make_pdf(folder / "holder.pdf", [runs])


def _pdf_text(path: Path) -> str:
    with pymupdf.open(path) as doc:
        return "\n".join(str(page.get_text()) for page in doc)


def test_neighbouring_lines_with_10_5_points_of_leading_survive(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job, _, _ = index_pdf(_holder_pdf(tmp_path, leading=10.5))
    capsys.readouterr()
    out = tmp_path / "out.pdf"
    code, data = run_cli(["redact", job.id, "--pdf-out", str(out)], capsys)
    assert code == 0 and data["pdf"]["boxes"] == 1
    text = _pdf_text(out)
    assert "Alamat kantor pusat Jakarta" in text and "Saldo akhir tercatat pada sistem" in text
    assert "Nasabah:" in text and "Budi" not in text


def test_another_file_at_the_stored_path_writes_no_pdf(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _holder_pdf(tmp_path)
    job, _, _ = index_pdf(pdf)
    capsys.readouterr()
    make_pdf(pdf, [[Text(60, 100, "Another document")]])
    out = tmp_path / "out.pdf"
    code, data = run_cli(["redact", job.id, "--pdf-out", str(out)], capsys)
    assert code == 1 and not out.exists()
    assert any("--pdf <path>" in line for line in data["help"])


def test_a_redacted_pdf_needs_the_original(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _holder_pdf(tmp_path)
    job, _, _ = index_pdf(pdf)
    capsys.readouterr()
    pdf.unlink()
    out = tmp_path / "out.pdf"
    code, data = run_cli(["redact", job.id, "--pdf-out", str(out)], capsys)
    assert code == 1 and not out.exists()
    assert any("--pdf <path>" in line for line in data["help"])
    assert not (job.dir / "redaction.json").exists()  # nothing was written


def test_redact_without_the_pdf_does_not_load_the_pdf_library(home: Path, tmp_path: Path) -> None:
    pdf = _holder_pdf(tmp_path)
    job, _, _ = index_pdf(pdf)
    pdf.unlink()
    script = (
        "import sys\nfrom analyze_document_axi import cli\n"
        f"status = cli.run(['redact', {job.id!r}])\n"
        "print('LOADED', [m for m in ('pymupdf', 'torch', 'transformers') if m in sys.modules])\n"
        "sys.exit(status)\n"
    )
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", script], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "LOADED []" in result.stdout


def test_a_value_that_survives_in_the_file_deletes_it_and_leaves_the_store_alone(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = DEV[0]
    job, _, _ = index_pdf(fixture_pdf(tmp_path / "pdf", fixture))
    capsys.readouterr()

    def copy_only(
        source: Path, out: Path, targets: Sequence[RedactTarget], terms: Sequence[str]
    ) -> RedactStats:
        shutil.copyfile(source, out)
        return RedactStats(2, 0, 0, 0, 0, 0, 0, 0, 0)

    monkeypatch.setattr(reader, "redact_pdf", copy_only)
    before = sorted(p.relative_to(home).as_posix() for p in home.rglob("*"))
    out = tmp_path / "out.pdf"
    code, data = run_cli(["redact", job.id, "--pdf-out", str(out)], capsys)
    assert code == 1 and not out.exists()
    shown = " ".join([data["error"], *data["help"]])
    assert "failed its check" in shown and "values still in its text layer" in shown
    assert all(value not in shown for _, value in gold_values(fixture))
    assert sorted(p.relative_to(home).as_posix() for p in home.rglob("*")) == before


def test_two_embedded_images_are_not_inspected(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = [Text(60, 100, "Nasabah: Budi Contoh"), Text(60, 124, "Saldo akhir tercatat")]
    pictures = [[Picture(60, 200, 100, 240, 100), Picture(120, 200, 160, 240, 200)]]
    job, _, _ = index_pdf(make_pdf(tmp_path / "in.pdf", [runs], images=pictures))
    capsys.readouterr()
    code, data = run_cli(["redact", job.id, "--pdf-out", str(tmp_path / "out.pdf")], capsys)
    assert code == 0 and data["pdf"]["images_not_inspected"] == 2
    assert "images" in " ".join(data["not_checked"])


def test_an_existing_output_needs_force(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job, _, _ = index_pdf(_holder_pdf(tmp_path))
    capsys.readouterr()
    out = tmp_path / "out.pdf"
    out.write_bytes(b"keep me")
    code, data = run_cli(["redact", job.id, "--pdf-out", str(out)], capsys)
    assert code == 1 and out.read_bytes() == b"keep me"
    assert any("--force" in line for line in data["help"])
    code, _ = run_cli(["redact", job.id, "--pdf-out", str(out), "--force"], capsys)
    assert code == 0 and "Budi" not in _pdf_text(out)
