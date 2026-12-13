"""`redact --model` on the eight invented documents (add-redaction U6, design A1 to A5, A7, A9).

Needs the extra `redact`, the pinned model folder (`ANALYZE_DOCUMENT_AXI_MODELS`) and a GPU; run it
alone with `uv run pytest -m gpu tests/test_redact_model_gpu.py -s`. The model is loaded once
through the real `load_detector` and shared by the eight runs; the measured table is printed at the
end. The acceptance column is "With `--model`" of the design: no labelled value leaks (A1, A2), at
most 1 of the 12 unlabelled values leaks complete and at most 2 partial (A3, A4).
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import importlib
import importlib.util
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from analyze_document_axi.commands import redact as redact_command
from analyze_document_axi.contracts import read_json
from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.redact import model_files
from analyze_document_axi.store import open_job
from redaction_fixtures import Fixture, fixture_pdf, gold_values
from test_redact_e2e import (
    FIXTURES,
    HELDOUT_PARTIAL_LIMIT,
    IDS,
    SURFACES,
    Run,
    by_set,
    cli_run,
    keep_share,
    labelled,
    leaks_of,
    strings,
    unlabelled,
)

MAX_UNLABELLED_COMPLETE = 1  # A3: of the 12 values without a label
MAX_UNLABELLED_PARTIAL = 2  # A4


def _available() -> bool:
    extra = all(importlib.util.find_spec(m) for m in ("torch", "transformers"))
    return extra and model_files.model_dir().is_dir()


pytestmark = [
    pytest.mark.gpu,
    pytest.mark.skipif(not _available(), reason="needs the extra `redact` and the model folder"),
]


@dataclass
class Measured:
    runs: list[Run]
    load_seconds: float
    peak_vram_mb: float
    device: str


def run_with_model(fixture: Fixture, folder: Path) -> Run:
    """`index`, then `redact --model --pdf-out`, `export` and a search per labelled value."""
    source, _, _ = index_pdf(fixture_pdf(folder / "pdf", fixture))
    pdf = folder / f"{fixture.name}-redacted.pdf"
    code, data = cli_run(["redact", source.id, "--model", "--pdf-out", str(pdf)])
    assert code == 0, data
    redacted = open_job(data["redacted_job"])
    job_texts = [s for f in sorted(redacted.dir.rglob("*.json")) for s in strings(read_json(f))]
    pack = folder / f"{fixture.name}-pack"
    assert cli_run(["export", redacted.id, "--out", str(pack)])[0] == 0
    pack_texts = [p.read_text(encoding="utf-8") for p in sorted(pack.rglob("*")) if p.is_file()]
    with pymupdf.open(pdf) as doc:
        pdf_text = "\n".join(str(page.get_text()) for page in doc)
    searched = sum(
        "hits" in cli_run(["search", redacted.id, value])[1] for _, value in labelled(fixture)
    )
    return Run(fixture, source, redacted, data, pdf, pdf_text, job_texts, pack_texts, searched)


@pytest.fixture(scope="module")
def measured(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Measured]:
    torch: Any = importlib.import_module("torch")  # the extra is optional: no static import

    folder = tmp_path_factory.mktemp("gpu")
    patch = pytest.MonkeyPatch()
    patch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(folder / "home"))
    loaded: list[Any] = []
    seconds: list[float] = []
    original = redact_command._load_model  # pyright: ignore[reportPrivateUsage]

    def load_once() -> Any:
        if not loaded:
            started = time.perf_counter()
            loaded.append(original())
            seconds.append(time.perf_counter() - started)
        return loaded[0]

    patch.setattr(redact_command, "_load_model", load_once)
    on_gpu = torch.cuda.is_available()
    if on_gpu:
        torch.cuda.reset_peak_memory_stats()
    try:
        runs = [run_with_model(f, folder) for f in FIXTURES]
        peak = torch.cuda.max_memory_allocated() / 1e6 if on_gpu else 0.0
        yield Measured(runs, seconds[0], peak, "cuda" if on_gpu else "cpu")
    finally:
        patch.undo()


def test_model_recorded_in_the_manifest_and_the_map(measured: Measured) -> None:
    pin = {"repo": model_files.REPO, "sha": model_files.REVISION}
    for run in measured.runs:
        assert run.data["detectors"] == "rules+model"
        info = run.redacted.manifest().get("redaction")
        assert info is not None and info["model"] == pin
        assert info["detectors"] == ["rules", "model"]
        assert read_json(Path(run.data["map"]))["model"] == pin
        assert "found by a model" in run.data["not_checked"][0]


@pytest.mark.parametrize("surface", SURFACES)
@pytest.mark.parametrize("index", range(len(FIXTURES)), ids=IDS)
def test_a1_no_labelled_value_stands_complete(measured: Measured, index: int, surface: str) -> None:
    run = measured.runs[index]
    assert leaks_of(run, surface, labelled(run.fixture)).complete == 0


@pytest.mark.parametrize("surface", SURFACES)
def test_a2_partial_leaks_of_labelled_values(measured: Measured, surface: str) -> None:
    dev = sum(
        leaks_of(r, surface, labelled(r.fixture)).partial for r in by_set(measured.runs, "dev")
    )
    held = sum(
        leaks_of(r, surface, labelled(r.fixture)).partial for r in by_set(measured.runs, "heldout")
    )
    assert dev == 0 and held <= HELDOUT_PARTIAL_LIMIT


def test_a3_unlabelled_values_stand_complete_at_most_once_in_twelve(measured: Measured) -> None:
    complete = sum(leaks_of(r, "job", unlabelled(r.fixture)).complete for r in measured.runs)
    assert complete <= MAX_UNLABELLED_COMPLETE


def test_a4_unlabelled_values_stand_partial_at_most_twice_in_twelve(measured: Measured) -> None:
    partial = sum(leaks_of(r, "job", unlabelled(r.fixture)).partial for r in measured.runs)
    assert partial <= MAX_UNLABELLED_PARTIAL


@pytest.mark.parametrize("name", ["dev", "heldout"])
def test_a5_the_text_to_keep_stays(measured: Measured, name: str) -> None:
    runs = by_set(measured.runs, name)
    assert keep_share(runs, "job") >= 0.97
    assert keep_share(runs, "pdf") >= 0.95


def test_a7_placeholders_per_document(measured: Measured) -> None:
    for run in measured.runs:
        assert run.data["entities"] <= 2 * len(gold_values(run.fixture))


def test_a9_search_finds_no_labelled_original(measured: Measured) -> None:
    assert [run.searched for run in measured.runs] == [0] * len(FIXTURES)


def test_report_the_measured_table(measured: Measured, capsys: pytest.CaptureFixture[str]) -> None:
    """Prints the numbers of the report (invented data only); never fails."""
    with capsys.disabled():
        print(
            f"\nmodel load {measured.load_seconds:.1f} s on {measured.device}, "
            f"peak GPU memory {measured.peak_vram_mb:.0f} MB"
        )
        print("fixture: ents/gold | lab complete job/pack/pdf | lab partial | unl complete/partial")
        for run in measured.runs:
            lab, unl = labelled(run.fixture), unlabelled(run.fixture)
            complete = "/".join(str(leaks_of(run, s, lab).complete) for s in SURFACES)
            found = leaks_of(run, "job", unl)
            print(
                f"{run.fixture.name}: {run.data['entities']}/{len(gold_values(run.fixture))} | "
                f"{complete} | {leaks_of(run, 'job', lab).partial} | "
                f"{found.complete}/{found.partial}"
            )
            for pair in unl:
                one = leaks_of(run, "job", [pair])
                if one.complete or one.partial:
                    kind = "complete" if one.complete else "partial"
                    print(f"    unlabelled {pair[0]} left {kind}: {pair[1]}")
        for name in ("dev", "heldout"):
            runs = by_set(measured.runs, name)
            print(
                f"{name}: keep job {keep_share(runs, 'job'):.3f} pdf {keep_share(runs, 'pdf'):.3f}"
            )
