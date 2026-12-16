"""The model detector and the redaction eval script (add-redaction U6), without a model.

The decoding of token labels into spans runs on a fake tagger, the loader on fake `torch` and
`transformers` modules, and the pinned-file check on a temporary models root, so none of it needs
the extra `redact`. The eval script runs on invented fixture PDFs in a temporary folder only.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import hashlib
import importlib
import importlib.util
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import toon_format

from analyze_document_axi.contracts import CliError
from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.redact import model, model_files
from analyze_document_axi.redact.model import (
    BATCH,
    ModelDetector,
    TokenTag,
    TorchTagger,
    Window,
    decode,
    entity_type,
)
from analyze_document_axi.redact.types import Unit
from analyze_document_axi.store import Job
from helpers import Text, make_pdf, run_cli
from redaction_fixtures import dev_fixtures, fixture_pdf, gold_values

PIN = {"repo": model_files.REPO, "sha": model_files.REVISION}
SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def tag(start: int, end: int, label: str, score: float = 0.9) -> TokenTag:
    return TokenTag(start, end, label, score)


class FakeTagger:
    """Answers with fixed windows per text and records what it was asked."""

    def __init__(self, answers: dict[str, list[Window]]) -> None:
        self.answers = answers
        self.asked: list[str] = []

    def tag(self, texts: Sequence[str]) -> list[list[Window]]:
        self.asked.extend(texts)
        return [self.answers.get(text, [[]]) for text in texts]


# --- pinned files (9.1) --------------------------------------------------------------------------


def test_the_pin_is_a_revision_and_four_sha256_values() -> None:
    assert len(model_files.REVISION) == 40 and int(model_files.REVISION, 16) >= 0
    assert model_files.REPO == "nusaterra/redakta-pdp-278m"
    assert [name for name, _ in model_files.FILES] == [
        "config.json",
        "model.safetensors",
        "tokenizer.json",
        "tokenizer_config.json",
    ]
    assert all(len(sha) == 64 and int(sha, 16) >= 0 for _, sha in model_files.FILES)


def test_the_folder_is_under_the_models_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_MODELS", str(tmp_path))
    assert model_files.model_dir() == tmp_path.absolute() / "redakta-pdp-278m"
    monkeypatch.delenv("ANALYZE_DOCUMENT_AXI_MODELS")
    assert model_files.model_dir().name == "redakta-pdp-278m"
    assert model_files.model_dir().parent.name == "models"


@pytest.fixture
def models(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A models root with a model folder of small files, and the pin set to their hashes."""
    root = tmp_path / "models"
    folder = root / model_files.FOLDER
    folder.mkdir(parents=True)
    pinned: list[tuple[str, str]] = []
    for name, _ in model_files.FILES:
        data = f"bytes of {name}".encode()
        (folder / name).write_bytes(data)
        pinned.append((name, hashlib.sha256(data).hexdigest()))
    monkeypatch.setattr(model_files, "FILES", tuple(pinned))
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_MODELS", str(root))
    return folder


def assert_fetch_help(error: CliError) -> None:
    assert error.code == 1
    assert any(
        line.startswith("Run `hf-safe-get nusaterra/redakta-pdp-278m --revision ")
        and model_files.REVISION in line
        and "--local-dir" in line
        for line in error.help
    )


def test_matching_files_pass(models: Path) -> None:
    assert model_files.require_model() == models


def test_a_missing_folder_names_the_folder_and_holds_the_fetch_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_MODELS", str(tmp_path / "nowhere"))
    with pytest.raises(CliError) as caught:
        model_files.require_model()
    assert str(tmp_path / "nowhere") in caught.value.message
    assert_fetch_help(caught.value)


def test_a_missing_file_names_the_file(models: Path) -> None:
    (models / "tokenizer.json").unlink()
    with pytest.raises(CliError) as caught:
        model_files.require_model()
    assert "tokenizer.json" in caught.value.message and "missing" in caught.value.message
    assert_fetch_help(caught.value)


def test_a_file_with_other_bytes_names_the_file(models: Path) -> None:
    (models / "model.safetensors").write_bytes(b"other bytes")
    with pytest.raises(CliError) as caught:
        model_files.require_model()
    assert "model.safetensors" in caught.value.message
    assert "pinned" in caught.value.message
    assert_fetch_help(caught.value)


# --- decoding (9.2) ------------------------------------------------------------------------------


def test_two_tokens_of_one_name_give_one_person_with_the_mean_score() -> None:
    text = "oleh Rina Teladan kemarin"
    windows = [[tag(0, 4, "O"), tag(5, 9, "B-NAMA", 0.9), tag(10, 17, "I-NAMA", 0.7)]]
    [span] = decode(windows, text)
    assert (span.start, span.end, span.type, span.detector) == (5, 17, "PERSON", "model")
    assert text[span.start : span.end] == "Rina Teladan"
    assert span.score == pytest.approx(0.8)


def test_the_label_map_and_unknown_labels() -> None:
    names = ("NAMA", "ALAMAT", "TTL", "NO_KK", "PASPOR", "NO_HP", "REKENING", "NIK", "NIP", "NPWP")
    assert [entity_type(n) for n in (*names, "EMAIL", "SOMETHING_NEW")] == [
        *("PERSON", "ADDRESS", "BIRTH", "KK", "PASSPORT", "PHONE", "ACCOUNT"),
        *("NIK", "NIP", "NPWP", "EMAIL", "ID"),
    ]
    [span] = decode([[tag(0, 3, "B-SOMETHING_NEW")]], "abc")
    assert span.type == "ID"


def test_a_token_seen_in_two_windows_counts_once() -> None:
    text = "kepada Rina Teladan Putri"
    first = [tag(0, 6, "O"), tag(7, 11, "B-NAMA", 0.6), tag(12, 19, "I-NAMA", 0.6)]
    second = [tag(7, 11, "B-NAMA", 0.9), tag(12, 19, "I-NAMA", 0.9), tag(20, 25, "I-NAMA", 0.9)]
    [span] = decode([first, second], text)
    assert (span.start, span.end) == (7, 25)
    assert span.score == pytest.approx(0.9)  # the more certain tag of each token wins


def test_b_starts_a_new_span_a_kind_change_splits_and_white_space_is_trimmed() -> None:
    text = "Budi Andi 123 456"
    windows = [[tag(0, 4, "B-NAMA"), tag(5, 9, "B-NAMA"), tag(10, 13, "B-NIK")]]
    windows[0].append(tag(14, 17, "I-NAMA"))
    spans = decode(windows, text)
    assert [(s.start, s.end, s.type) for s in spans] == [
        *((0, 4, "PERSON"), (5, 9, "PERSON"), (10, 13, "NIK"), (14, 17, "PERSON")),
    ]
    # an I tag after O still opens a span; the white space an offset took in is trimmed
    spans = decode([[tag(0, 1, "O"), tag(1, 7, "I-NAMA", 0.8), tag(8, 9, "O")]], "a  Dewi  b")
    assert [(s.start, s.end) for s in spans] == [(3, 7)]


def test_a_span_inside_the_cell_prefix_is_dropped_and_the_others_are_shifted() -> None:
    prefix = "Nama Penerima: "
    text = prefix + "Rina Teladan"
    tagger = FakeTagger(
        {
            text: [
                [
                    tag(0, 4, "B-NAMA"),  # inside the prefix
                    tag(len(prefix), len(prefix) + 4, "B-NAMA", 0.95),
                    tag(len(prefix) + 5, len(prefix) + 12, "I-NAMA", 0.95),
                ]
            ]
        }
    )
    unit = Unit("cell", 3, 2, "Rina Teladan", context="Nama Penerima")
    [spans] = ModelDetector(tagger, PIN).detect([unit])
    assert tagger.asked == [text]
    assert [(s.start, s.end, s.type) for s in spans] == [(0, 12, "PERSON")]
    assert spans[0].score == pytest.approx(0.95)


def test_a_span_that_reaches_over_the_prefix_is_clipped_to_the_text() -> None:
    text = "Nama: Rina"
    tagger = FakeTagger({text: [[tag(0, 4, "B-NAMA"), tag(6, 10, "I-NAMA")]]})
    [spans] = ModelDetector(tagger, PIN).detect([Unit("cell", 0, 0, "Rina", context="Nama")])
    assert [(s.start, s.end) for s in spans] == [(0, 4)]


def test_only_a_body_cell_gets_a_prefix_and_empty_units_are_not_sent() -> None:
    tagger = FakeTagger({})
    units = [
        Unit("block", 0, -1, "Plain text", context="ignored"),
        Unit("cell", 1, 0, "Header", context=""),
        Unit("section", 0, -1, "   "),
        Unit("cell", 2, 1, "Body", context="Col"),
    ]
    detector = ModelDetector(tagger, PIN)
    assert detector.detect(units) == [[], [], [], []] and detector.detect([]) == []
    assert tagger.asked == ["Plain text", "Header", "Col: Body"]
    assert detector.name == "model" and detector.pin == PIN


# --- the torch tagger without torch (windows, owners, out of memory) -----------------------------


class OutOfMemory(Exception):
    pass


class FakeRun(TorchTagger):
    """`TorchTagger` with the tensor step replaced: id 11 is a name token, the rest is `O`."""

    def __init__(self, windows: list[list[tuple[int, int, int]]], limit: int = 99) -> None:
        torch = SimpleNamespace(
            cuda=SimpleNamespace(OutOfMemoryError=OutOfMemory, empty_cache=lambda: None)
        )
        config = SimpleNamespace(id2label={"0": "O", "1": "B-NAMA", "2": "I-NAMA"})
        tokenizer = SimpleNamespace(pad_token_id=1)
        super().__init__(torch, SimpleNamespace(config=config), tokenizer, "cpu")
        self.windows = windows
        self.limit = limit
        self.calls: list[int] = []

    def _encode(self, texts: Sequence[str]) -> dict[str, Any]:
        ids = [[0, *(token[2] for token in window), 2] for window in self.windows]
        offsets = [[(0, 0), *((t[0], t[1]) for t in window), (0, 0)] for window in self.windows]
        owners = [min(n, len(texts) - 1) for n in range(len(self.windows))]
        return {"input_ids": ids, "offset_mapping": offsets, "overflow_to_sample_mapping": owners}

    def _run(self, rows: Sequence[Sequence[int]]) -> tuple[list[list[int]], list[list[float]]]:
        self.calls.append(len(rows))
        if len(rows) > self.limit:
            raise OutOfMemory
        labels = [[1 if t == 11 else 0 for t in row] for row in rows]
        return labels, [[0.9] * len(row) for row in rows]


def test_the_torch_tagger_builds_windows_per_text_without_special_tokens() -> None:
    windows = [[(0, 4, 11), (5, 8, 7)], [(0, 3, 5)], [(2, 6, 11)]]
    tagger = FakeRun(windows)
    result = tagger.tag(["first", "second"])
    assert [len(w) for w in result] == [1, 2]  # window 0 -> text 0; windows 1, 2 -> text 1
    assert result[0][0] == [tag(0, 4, "B-NAMA"), tag(5, 8, "O")]
    assert tagger.tag([]) == []


def test_an_out_of_memory_halves_the_batch_and_every_window_is_still_tagged() -> None:
    windows = [[(0, 2, 11)] for _ in range(BATCH + 1)]
    tagger = FakeRun(windows, limit=2)
    result = tagger.tag(["text"])
    assert tagger.calls[:3] == [BATCH, BATCH // 2, BATCH // 4]
    assert len(result[0]) == BATCH + 1 and all(w == [tag(0, 2, "B-NAMA")] for w in result[0])


def test_a_single_window_that_does_not_fit_is_an_error() -> None:
    tagger = FakeRun([[(0, 2, 11)]], limit=0)
    with pytest.raises(CliError, match="out of GPU memory"):
        tagger.tag(["text"])


# --- the loader (9.2) ----------------------------------------------------------------------------


def test_importing_the_module_loads_neither_library() -> None:
    script = (
        "import sys\nimport analyze_document_axi.redact.model\n"
        "print([m for m in ('torch', 'transformers', 'pymupdf') if m in sys.modules])\n"
    )
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", script], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[]"


def extra(monkeypatch: pytest.MonkeyPatch, *, missing: tuple[str, ...] = ()) -> None:
    """Make `find_spec` say that the extra's libraries are there, except those in `missing`."""

    def find_spec(name: str, *args: Any, **kwargs: Any) -> object | None:
        return None if name in missing else object()

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)


def indexed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Job:
    job, _, _ = index_pdf(make_pdf(tmp_path / "a.pdf", [[Text(60, 100, "Nasabah: Budi Contoh")]]))
    capsys.readouterr()
    return job


def test_without_the_extra_the_error_names_it(monkeypatch: pytest.MonkeyPatch) -> None:
    extra(monkeypatch, missing=("torch", "transformers"))
    with pytest.raises(CliError) as caught:
        model.load_detector()
    assert caught.value.code == 1
    assert '"redact"' in caught.value.message and "torch" in caught.value.message
    assert any("analyze-document-axi[redact]" in line for line in caught.value.help)


def test_the_command_fails_before_any_write_without_the_extra(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    job = indexed(tmp_path, capsys)
    before = sorted(p.name for p in (home / "jobs").iterdir())
    extra(monkeypatch, missing=("torch",))
    code, data = run_cli(["redact", job.id, "--model"], capsys)
    assert code == 1 and "redact" in data["error"]
    assert any("analyze-document-axi[redact]" in line for line in data["help"])
    assert sorted(p.name for p in (home / "jobs").iterdir()) == before
    assert not (job.dir / "redaction.json").exists()


def test_without_the_model_folder_the_command_names_the_folder_and_the_fetch_command(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    job = indexed(tmp_path, capsys)
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_MODELS", str(tmp_path / "none"))
    extra(monkeypatch)
    code, data = run_cli(["redact", job.id, "--model"], capsys)
    assert code == 1 and str(tmp_path / "none") in data["error"]
    assert any("hf-safe-get nusaterra/redakta-pdp-278m --revision" in x for x in data["help"])
    assert not (job.dir / "redaction.json").exists()


def test_the_loader_sets_the_environment_before_the_import_and_passes_the_flags(
    models: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "USE_HUB_KERNELS"):
        monkeypatch.delenv(name, raising=False)
    extra(monkeypatch)
    seen: dict[str, Any] = {}

    class Auto:
        def __init__(self, kind: str) -> None:
            self.kind = kind

        def from_pretrained(self, path: str, **options: Any) -> Any:
            seen[self.kind] = (path, options)
            config = SimpleNamespace(id2label={"0": "O"})
            return SimpleNamespace(config=config, to=self.move, eval=lambda: None)

        @staticmethod
        def move(device: str) -> None:
            seen["device"] = device

    torch = SimpleNamespace(
        cuda=SimpleNamespace(is_available=lambda: False), float16="f16", float32="f32"
    )
    logging = SimpleNamespace(
        set_verbosity_error=lambda: seen.setdefault("quiet", True),
        disable_progress_bar=lambda: None,
    )
    transformers = SimpleNamespace(
        AutoTokenizer=Auto("tokenizer"),
        AutoModelForTokenClassification=Auto("model"),
        logging=logging,
    )

    def fake_import(name: str) -> Any:
        seen.setdefault("env_at_import", {}).setdefault(
            name, {k: os.environ.get(k) for k in ("HF_HUB_OFFLINE", "USE_HUB_KERNELS")}
        )
        return {"torch": torch, "transformers": transformers}[name]

    monkeypatch.setattr(importlib, "import_module", fake_import)
    detector = model.load_detector()
    assert detector.name == "model" and detector.pin == PIN
    assert seen["env_at_import"]["torch"] == {"HF_HUB_OFFLINE": "1", "USE_HUB_KERNELS": "NO"}
    loading = {"trust_remote_code": False, "local_files_only": True}
    assert seen["tokenizer"] == (str(models), loading)
    flags = {"use_safetensors": True, "use_kernels": False, "dtype": "f32"}
    assert seen["model"] == (str(models), {**flags, **loading})
    assert seen["device"] == "cpu" and seen["quiet"] is True


# --- the eval script (9.4) -----------------------------------------------------------------------

Script = Callable[..., tuple[int, str, dict[str, Any]]]
COLUMNS = {
    *("n", "ents", "occs", "self_leak", "fragments", "res_digits", "res_email", "res_phone"),
    *("src_tokens", "red_tokens", "ms"),
}


@pytest.fixture
def script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Script:
    """`eval_redaction.main` run inside `tmp_path` (its `runs/` folder and default folder)."""
    if not (SCRIPTS / "eval_redaction.py").is_file():
        pytest.skip("the dev script is not in this tree")
    monkeypatch.syspath_prepend(str(SCRIPTS))
    monkeypatch.chdir(tmp_path)
    module = importlib.import_module("eval_redaction")

    def run(*argv: str) -> tuple[int, str, dict[str, Any]]:
        code = module.main(list(argv))
        captured = capsys.readouterr()
        return code, captured.out + captured.err, toon_format.loads(captured.out.strip())

    return run


@pytest.fixture
def pdf_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "pdfs"
    for fixture in dev_fixtures():
        fixture_pdf(folder, fixture)
    return folder


def test_the_script_prints_one_row_per_document_and_no_value(
    script: Script, pdf_folder: Path, tmp_path: Path
) -> None:
    code, printed, data = script("--dir", str(pdf_folder))
    assert code == 0 and data["detectors"] == "rules" and data["dir_pdfs"] == 4
    rows = data["documents"]
    assert [r["n"] for r in rows] == [1, 2, 3, 4] and set(rows[0]) == COLUMNS
    assert all(r["self_leak"] == 0 and r["res_email"] == 0 and r["res_phone"] == 0 for r in rows)
    assert all(r["ents"] > 0 and r["occs"] >= r["ents"] for r in rows)
    assert all(r["src_tokens"] > 0 and r["red_tokens"] > 0 for r in rows)
    for row in rows:
        mine = [t for t in data["types"] if t["n"] == row["n"]]
        assert sum(t["values"] for t in mine) == row["ents"]
        assert sum(t["occurrences"] for t in mine) == row["occs"]
    for fixture in dev_fixtures():
        assert not any(value in printed for _, value in gold_values(fixture))
    assert not any(word in printed for word in ("statement", "letter", ".pdf", "PERSON_"))
    assert not list((tmp_path / "runs").rglob("*"))  # the scratch store is removed


def test_the_script_shows_file_names_only_with_names(script: Script, pdf_folder: Path) -> None:
    code, _, data = script("--dir", str(pdf_folder), "--names")
    assert code == 0
    assert [r["file"] for r in data["documents"]] == [
        "letter-en.pdf",
        "letter-id.pdf",
        "statement-en.pdf",
        "statement-id.pdf",
    ]


def test_the_script_with_pdf_adds_the_pdf_columns_and_deletes_the_files(
    script: Script, pdf_folder: Path, tmp_path: Path
) -> None:
    code, _, data = script("--dir", str(pdf_folder), "--pdf", "--keep")
    assert code == 0
    for row in data["documents"]:
        assert row["pdf_boxes"] > 0 and row["pdf_fallback"] == 0
        assert (row["pdf_leak"], row["pdf_objects"], row["pdf_ok"]) == (0, 0, True)
    kept = tmp_path / data["store"]
    assert kept.is_dir() and not list(kept.rglob("*.pdf"))  # every written PDF is gone


def test_a_missing_or_empty_folder_is_an_empty_table(script: Script, tmp_path: Path) -> None:
    code, _, data = script()  # the default folder `resources/evals` does not exist here
    assert code == 0 and data["dir_pdfs"] == 0 and data["documents"] == []
    (tmp_path / "empty").mkdir()
    code, _, data = script("--dir", "empty")
    assert code == 0 and data["documents"] == [] and not (tmp_path / "runs").exists()


def test_a_failing_document_is_reported_without_its_file_name(
    script: Script, tmp_path: Path
) -> None:
    folder = tmp_path / "pdfs"
    folder.mkdir()
    (folder / "secret-name.pdf").write_bytes(b"not a pdf")
    code, printed, data = script("--dir", str(folder))
    assert code == 1 and data["documents"] == [] and data["failed"][0]["n"] == 1
    assert "secret-name" not in printed
