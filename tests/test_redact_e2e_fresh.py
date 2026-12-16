"""Redaction end to end on the six `fresh` documents (A5), with the rules only.

The documents are the invented set that the rules were written against. They run through the real
commands: `index`, `redact <job> --pdf-out`, `export` of the redacted job and `search` for every
labelled value. The leak is measured on the redacted job, on the files of its export pack and on the
text of the redacted PDF. Only the values with a label must be gone; the values in running text are
counted and not gated, because rules do not find them.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Iterator
from pathlib import Path

import pymupdf
import pytest

from analyze_document_axi.contracts import read_json
from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.store import open_job
from redaction_fixtures import Fixture
from redaction_fixtures_fresh import fresh_fixtures
from redaction_fixtures_lines import line_fixture_pdf
from test_redact_e2e import (
    SURFACES,
    Run,
    cli_run,
    keep_share,
    labelled,
    leaks_of,
    strings,
    unlabelled,
)

FIXTURES = fresh_fixtures()
IDS = [f.name for f in FIXTURES]
KEEP_JOB = 0.99
KEEP_PDF = 0.97


def run_fixture(fixture: Fixture, folder: Path) -> Run:
    source, _, _ = index_pdf(line_fixture_pdf(folder / "pdf", fixture))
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
    folder = tmp_path_factory.mktemp("e2e-fresh")
    patch = pytest.MonkeyPatch()
    patch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(folder / "home"))
    try:
        yield [run_fixture(f, folder) for f in FIXTURES]
    finally:
        patch.undo()


def test_the_set_is_the_six_documents() -> None:
    assert len(FIXTURES) == 6
    assert sum(len(labelled(f)) for f in FIXTURES) == 22
    assert sum(len(unlabelled(f)) for f in FIXTURES) == 12


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize("index", range(len(FIXTURES)), ids=IDS)
def test_a5_no_labelled_value_stands_complete(runs: list[Run], index: int, surface: str) -> None:
    run = runs[index]
    assert leaks_of(run, surface, labelled(run.fixture)).complete == 0


@pytest.mark.parametrize("surface", SURFACES)
def test_a5_no_labelled_value_stands_in_part(runs: list[Run], surface: str) -> None:
    assert sum(leaks_of(r, surface, labelled(r.fixture)).partial for r in runs) == 0


def test_a5_search_finds_no_labelled_value(runs: list[Run]) -> None:
    assert [run.searched for run in runs] == [0] * len(FIXTURES)


def test_a5_the_text_to_keep_stays(runs: list[Run]) -> None:
    assert keep_share(runs, "job") >= KEEP_JOB
    assert keep_share(runs, "pdf") >= KEEP_PDF


def test_values_in_running_text_are_counted_not_gated(runs: list[Run]) -> None:
    for run in runs:
        found = leaks_of(run, "job", unlabelled(run.fixture))
        assert 0 <= found.complete <= found.values == len(unlabelled(run.fixture))


def test_the_output_says_the_rules_do_not_read_running_text(runs: list[Run]) -> None:
    for run in runs:
        first = run.data["not_checked"][0]
        assert first.startswith("names and addresses without a label")
        assert "running text" in first and "--model" in first
        assert f"redact {run.source.id} --model" in run.data["help"][-1]
