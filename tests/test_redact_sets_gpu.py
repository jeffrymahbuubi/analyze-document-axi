"""The arm rules+model on the three invented sets (A3), with the table printed at the end.

Needs the extra `redact`, the pinned model folder (`ANALYZE_DOCUMENT_AXI_MODELS`) and a GPU; run it
alone with `uv run pytest -m gpu tests/test_redact_sets_gpu.py -s`. The model is loaded once through
the real `load_detector`. The limits: no labelled value complete on any set, at most 2 partial on
the held-out set; on `fresh` at most 2 of the 12 values in running text left complete and at least
54 of the 56 strings to keep; on `dev` and `heldout` together at most 1 of 12 complete and 2 in
part, and at least 97 % of the strings to keep.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import importlib.util
from collections.abc import Iterator
from pathlib import Path

import pytest

from analyze_document_axi.redact import model_files
from analyze_document_axi.redact.model import load_detector
from analyze_document_axi.redact.rules import RulesDetector
from redaction_sets import SetScore, score_set, table

NAMES = ("dev", "heldout", "fresh")
HELDOUT_PARTIAL_LIMIT = 2  # of the 34 labelled values of the held-out set
FRESH_UNLABELLED_COMPLETE = 2  # of the 12 values in running text
FRESH_KEEP = 54  # of 56
OLD_UNLABELLED_COMPLETE = 1  # of the 12 values of dev and heldout together
OLD_UNLABELLED_PARTIAL = 2
OLD_KEEP_SHARE = 0.97


def _available() -> bool:
    extra = all(importlib.util.find_spec(m) for m in ("torch", "transformers"))
    return extra and model_files.model_dir().is_dir()


pytestmark = [
    pytest.mark.gpu,
    pytest.mark.skipif(not _available(), reason="needs the extra `redact` and the model folder"),
]


@pytest.fixture(scope="module")
def scores(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, SetScore]]:
    folder: Path = tmp_path_factory.mktemp("sets-gpu")
    patch = pytest.MonkeyPatch()
    patch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(folder / "home"))
    try:
        detectors = [RulesDetector(), load_detector()]
        yield {name: score_set(name, detectors, folder) for name in NAMES}
    finally:
        patch.undo()


@pytest.mark.parametrize("name", NAMES)
def test_no_labelled_value_stands_complete(scores: dict[str, SetScore], name: str) -> None:
    assert scores[name].labelled[0] == 0


def test_partial_leaks_of_labelled_values(scores: dict[str, SetScore]) -> None:
    assert scores["dev"].labelled[1] == 0
    assert scores["fresh"].labelled[1] == 0
    assert scores["heldout"].labelled[1] <= HELDOUT_PARTIAL_LIMIT


def test_fresh_running_text_and_keep_strings(scores: dict[str, SetScore]) -> None:
    fresh = scores["fresh"]
    assert fresh.labelled == (0, 0, 22)
    assert fresh.unlabelled[0] <= FRESH_UNLABELLED_COMPLETE
    assert fresh.keep[0] >= FRESH_KEEP and fresh.keep[1] == 56


def test_dev_and_heldout_running_text_and_keep_strings(scores: dict[str, SetScore]) -> None:
    old = [scores["dev"], scores["heldout"]]
    assert sum(s.unlabelled[0] for s in old) <= OLD_UNLABELLED_COMPLETE
    assert sum(s.unlabelled[1] for s in old) <= OLD_UNLABELLED_PARTIAL
    assert sum(s.keep[0] for s in old) / sum(s.keep[1] for s in old) >= OLD_KEEP_SHARE


def test_report_the_measured_table(
    scores: dict[str, SetScore], capsys: pytest.CaptureFixture[str]
) -> None:
    """Prints the table of the three sets (invented data only); never fails."""
    with capsys.disabled():
        print("\n" + table([("rules+model", scores[name]) for name in NAMES]))
        for name in NAMES:
            for miss in scores[name].misses:
                print(f"    {name}: {miss.type} left {miss.kind}: {miss.value}")
            for document, piece in scores[name].lost:
                print(f"    {name}: lost [{document}] {piece}")
            for document, kind, value in scores[name].extras:
                print(f"    {name}: extra {kind} [{document}] {value}")
