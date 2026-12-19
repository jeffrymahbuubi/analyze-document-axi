"""`redact <job>`: scenarios of the redaction spec, with a fake detector and a fake PDF writer.

The store lives in `tmp_path` only. Every name and number here is invented.
"""

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import Block, CliError, PageRecord, Section, read_json
from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.redact.types import Entity, Span, Unit
from helpers import make_block, make_job, make_table_block
from redaction_fixtures import dev_fixtures, fixture_pdf, gold_values

JOB = "0123456789abcdef"
SOURCE_SHA = (JOB * 4)[:64]
NAME = "Budi Contoh"
ACCOUNT = "123-456-7890"
REDACTED = hashlib.sha256(f"redact|{SOURCE_SHA}".encode()).hexdigest()[:16]
PDF_FIELDS = {
    "file": "out.pdf",
    "pages": 2,
    "boxes": 7,
    "fallback_boxes": 0,
    "removed": "metadata 2, bookmarks 1, links 1, annotations 1, form fields 0, embedded files 1",
    "images_not_inspected": 0,
    "verify": "0 of 7 values found in the text layer, metadata and objects of the file",
}


@pytest.fixture(autouse=True)
def _redact_registered(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setitem(COMMANDS, "redact", "analyze_document_axi.commands.redact")


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, Any]:
    """Exit code, the raw stdout and stdout decoded as TOON."""
    code = cli.run(argv)
    raw = capsys.readouterr().out
    return code, raw, toon_format.loads(raw.strip())


def _blocks() -> list[Block]:
    table = make_table_block(
        1,
        3,
        [["Tanggal", "Keterangan", "Saldo"], ["01/12", "TRANSFER KE BUDI CONTOH", "1.250.000,00"]],
        header_rows=1,
        top=200,
    )
    return [
        make_block(1, 0, "Laporan Rekening", kind="heading"),
        make_block(1, 1, f"Nasabah: {NAME}"),
        make_block(1, 2, f"No. Rekening: {ACCOUNT}"),
        table,
    ]


def _pages(blocks: Sequence[Block]) -> list[PageRecord]:
    return [{"page": 1, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 4}]


def _statement(home: Path, *, file: str = "statement.pdf") -> None:
    blocks = _blocks()
    make_job(home, pages=_pages(blocks), blocks=blocks, job_id=JOB, file=file)


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class _Model:
    """A stand-in for the model detector: finds `Rina Teladan` as a person."""

    name = "model"
    pin: dict[str, str] | None = None  # set in __init__

    def __init__(self) -> None:
        self.pin = {"repo": "example/model", "sha": "a" * 40}

    def detect(self, units: Sequence[Unit]) -> list[list[Span]]:
        out: list[list[Span]] = []
        for unit in units:
            at = unit.text.find("Rina Teladan")
            out.append([Span(at, at + 12, "PERSON", 0.9, "model")] if at >= 0 else [])
        return out


# --- redact an indexed document ----------------------------------------------------------------


def test_statement_with_a_holder_name_and_an_account_number(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    code, _, data = _run(["redact", JOB], capsys)
    assert code == 0
    assert data["redacted_job"] == REDACTED
    assert data["detectors"] == "rules"
    assert data["entities"] == 2
    assert [row["type"] for row in data["types"]] == ["PERSON", "ACCOUNT"]
    assert data["types"][0] == {"type": "PERSON", "values": 1, "occurrences": 2}
    code, _, page = _run(["page", REDACTED, "--page", "1"], capsys)  # `page` is registered
    assert code == 0
    text = json.dumps(page, ensure_ascii=False)
    assert "Nasabah: <PERSON_1>" in text and "No. Rekening: <ACCOUNT_1>" in text
    assert "TRANSFER KE <PERSON_1>" in text and "1.250.000,00" in text


def test_the_output_has_the_frozen_keys_in_order(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    _, _, data = _run(["redact", JOB], capsys)
    assert list(data) == [
        "job",
        "file",
        "redacted_job",
        "detectors",
        "entities",
        "occurrences",
        "count",
        "types",
        "checked",
        "not_checked",
        "self_check",
        "fragments_left",
        "map",
        "note",
        "help",
    ]
    assert data["checked"] == "text of 3 blocks, 6 table cells and 0 section titles"
    assert data["self_check"] == "0 of 2 values found in the redacted job"
    assert data["note"] == "no detector finds everything: review the result before you share it"
    helps = " ".join(data["help"])
    assert f"export {REDACTED} --out <dir>" in helps
    assert f'search {REDACTED} "<PERSON_1>"' in helps
    assert f"redact {JOB} --pdf-out <file>.pdf" in helps
    assert f"redact {JOB} --model" in helps
    assert len(data["help"]) == 4  # the cap: the page line makes room for the model line


def test_nothing_to_redact(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = [make_block(1, 0, "Biaya administrasi 1.250.000,00 pada 05/12/2026")]
    make_job(home, pages=_pages(blocks), blocks=blocks, job_id=JOB)
    code, _, data = _run(["redact", JOB], capsys)
    assert code == 0
    assert data["entities"] == 0 and data["occurrences"] == 0
    assert data["types"] == []
    assert data["self_check"] == "0 of 0 values found in the redacted job"
    assert not any("search" in line for line in data["help"])
    assert (home / "jobs" / REDACTED / "manifest.json").is_file()
    assert read_json(home / "jobs" / REDACTED / "blocks.json")[0]["text"] == blocks[0]["text"]


def test_run_twice_gives_the_same_job_and_the_same_files(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    first = _run(["redact", JOB], capsys)[2]
    folder = home / "jobs" / REDACTED
    before = {n: (folder / f"{n}.json").read_bytes() for n in ("pages", "blocks", "sections")}
    second = _run(["redact", JOB], capsys)[2]
    assert first["redacted_job"] == second["redacted_job"] == REDACTED
    assert before == {n: (folder / f"{n}.json").read_bytes() for n in before}


def test_core_install_uses_the_rules_only(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _statement(home)
    _, _, data = _run(["redact", JOB], capsys)
    assert data["detectors"] == "rules"
    manifest = read_json(home / "jobs" / REDACTED / "manifest.json")
    assert manifest["redaction"]["detectors"] == ["rules"]
    assert manifest["redaction"]["model"] is None


def test_the_model_is_loaded_and_its_spans_join_the_rules(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = [
        make_block(1, 0, f"Nasabah: {NAME}"),
        make_block(1, 1, "disetujui oleh Rina Teladan pada rapat itu"),
        make_block(1, 2, "Kartu 4111 1111 1111 1111 dipakai"),
    ]
    make_job(home, pages=_pages(blocks), blocks=blocks, job_id=JOB)
    _, _, rules = _run(["redact", JOB], capsys)
    assert rules["entities"] == 2 and rules["detectors"] == "rules"
    monkeypatch.setattr("analyze_document_axi.redact.model.load_detector", lambda: _Model())
    code, _, data = _run(["redact", JOB, "--model"], capsys)
    assert code == 0
    assert data["detectors"] == "rules+model"
    assert data["entities"] == 3  # the card is found by the rules, the signer by the model
    assert data["redacted_job"] == rules["redacted_job"]  # one redacted job per source
    assert sorted(p.name for p in (home / "jobs").iterdir()) == sorted([JOB, REDACTED])
    text = (home / "jobs" / REDACTED / "blocks.json").read_text(encoding="utf-8")
    assert "Rina Teladan" not in text and "4111" not in text
    manifest = read_json(home / "jobs" / REDACTED / "manifest.json")
    assert manifest["redaction"]["detectors"] == ["rules", "model"]
    assert manifest["redaction"]["model"] == {"repo": "example/model", "sha": "a" * 40}
    mapping = read_json(home / "jobs" / JOB / "redaction.json")
    assert mapping["model"] == {"repo": "example/model", "sha": "a" * 40}
    assert any("model, which may miss" in line for line in data["not_checked"])


@pytest.mark.skipif(
    importlib.util.find_spec("torch") is not None, reason="the extra `redact` is installed"
)
def test_model_without_the_extra_fails_before_anything_is_written(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    before = _tree(home)
    code, _, data = _run(["redact", JOB, "--model"], capsys)  # the stub of this build
    assert code == 1
    assert "error" in data and data["help"]
    assert _tree(home) == before


def test_the_model_loader_error_reaches_the_user(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def missing() -> object:
        raise CliError('the extra "redact" is not installed', help=["Run `uv sync --extra redact`"])

    monkeypatch.setattr("analyze_document_axi.redact.model.load_detector", missing)
    _statement(home)
    code, _, data = _run(["redact", JOB, "--model"], capsys)
    assert code == 1 and '"redact"' in data["error"]
    assert "--extra redact" in data["help"][0]
    assert not (home / "jobs" / REDACTED).exists()


def _replaces_nothing(
    blocks: Sequence[Block], sections: Sequence[Section], entities: Sequence[Entity]
) -> tuple[list[Block], list[Section]]:
    return list(blocks), list(sections)


def _named_after_the_holder(source_job_id: str, _kind: str = "pdf") -> str:
    return f"{NAME}.pdf"


# --- fail closed -------------------------------------------------------------------------------


def test_a_value_that_would_remain_writes_nothing(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    monkeypatch.setattr("analyze_document_axi.commands.redact.redact_artifacts", _replaces_nothing)
    before = _tree(home)
    code, raw, data = _run(["redact", JOB], capsys)
    assert code == 1
    assert "self-check failed: 2 of 2 detected values would still stand" in data["error"]
    assert NAME not in raw and ACCOUNT not in raw
    assert _tree(home) == before  # no redacted job, no map
    assert not (home / "jobs" / JOB / "redaction.json").exists()


def test_a_failed_self_check_leaves_an_earlier_redacted_job_as_it_was(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    _run(["redact", JOB], capsys)
    before = _tree(home)
    monkeypatch.setattr("analyze_document_axi.commands.redact.redact_artifacts", _replaces_nothing)
    assert _run(["redact", JOB], capsys)[0] == 1
    assert _tree(home) == before


def test_the_manifest_is_part_of_the_self_check(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home, file="Budi Contoh statement.pdf")
    monkeypatch.setattr("analyze_document_axi.redact.jobs.redacted_name", _named_after_the_holder)
    before = _tree(home)
    code, _, data = _run(["redact", JOB], capsys)
    assert code == 1 and "self-check failed" in data["error"]
    assert _tree(home) == before


# --- nothing original is printed ---------------------------------------------------------------


@pytest.mark.parametrize("fixture", dev_fixtures(), ids=lambda f: f.name)
def test_the_output_holds_counts_only(
    fixture: Any, home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job, _, _ = index_pdf(fixture_pdf(tmp_path / "pdf", fixture))
    capsys.readouterr()
    code, raw, data = _run(["redact", job.id], capsys)
    assert code == 0
    mapping = read_json(Path(data["map"]))
    originals = [e["value"] for e in mapping["entities"]] + [v for _, v in gold_values(fixture)]
    for value in originals:
        assert value not in raw
    assert Path(data["map"]).parent == job.dir
    assert json.dumps(mapping, ensure_ascii=False) not in raw
    assert data["file"].startswith("redacted-")


# --- what was checked and what was not ---------------------------------------------------------


def test_rules_only_says_what_was_not_checked(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    _, _, data = _run(["redact", JOB], capsys)
    lines = data["not_checked"]
    assert lines[0].startswith("names and addresses without a label")
    assert "running text" in lines[0] and '"redact"' in lines[0]
    assert "a label the rules do not know" in lines[0]
    assert "--model is advised for documents with personal data" in lines[0]
    assert lines[1] == "text inside images and figures"
    assert lines[2].startswith("amounts, dates, organisation names")
    assert len(lines) == 3


def test_rules_only_ends_with_the_help_line_for_the_model(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    _, _, data = _run(["redact", JOB], capsys)
    last = data["help"][-1]
    assert f"redact {JOB} --model" in last
    assert "running text" in last and '"redact"' in last
    assert "advised for documents with personal data" in last
    assert sum("--model" in line for line in data["help"]) == 1


def test_rules_only_help_line_comes_after_the_pdf_line(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    _, _, data = _run(["redact", JOB], capsys)
    helps = data["help"]
    pdf_at = next(i for i, line in enumerate(helps) if "--pdf-out" in line)
    assert pdf_at < len(helps) - 1 and "--model" in helps[-1]


def test_with_the_model_the_first_line_says_it_may_miss_some(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("analyze_document_axi.redact.model.load_detector", lambda: _Model())
    _statement(home)
    _, _, data = _run(["redact", JOB, "--model"], capsys)
    assert data["not_checked"][0] == "names and addresses are found by a model, which may miss some"
    assert len(data["not_checked"]) == 3
    assert not any("--model" in line for line in data["help"])


# --- errors ------------------------------------------------------------------------------------


def test_redacting_a_redacted_job_is_refused(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    _run(["redact", JOB], capsys)
    code, _, data = _run(["redact", REDACTED], capsys)
    assert code == 1
    assert f"redact {JOB}" in data["help"][0]


def test_pdf_without_pdf_out_is_a_usage_error(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _statement(home)
    code, _, data = _run(["redact", JOB, "--pdf", "x.pdf"], capsys)
    assert code == 2 and "--pdf needs --pdf-out" in data["error"]


def test_pdf_out_must_end_in_pdf(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _statement(home)
    code, _, data = _run(["redact", JOB, "--pdf-out", "out.txt"], capsys)
    assert code == 2 and ".pdf" in data["error"]


def test_pdf_out_may_not_be_the_source_pdf(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job, _, _ = index_pdf(fixture_pdf(tmp_path / "pdf", dev_fixtures()[0]))
    capsys.readouterr()
    manifest = job.manifest()
    code, _, _ = _run(["redact", job.id, "--pdf-out", manifest["source"]["path"]], capsys)
    assert code == 2
    other = tmp_path / "copy.pdf"
    shutil.copy(manifest["source"]["path"], other)
    code, _, _ = _run(["redact", job.id, "--pdf-out", str(other), "--pdf", str(other)], capsys)
    assert code == 2
    assert other.read_bytes() == Path(manifest["source"]["path"]).read_bytes()


def test_an_unknown_job_is_an_error(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _, data = _run(["redact", "ffff"], capsys)
    assert code == 1 and "no job id starts with ffff" in data["error"]


# --- modules loaded (A11) ----------------------------------------------------------------------

_BUILD = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[2])
from helpers import make_block, make_job
blocks = [make_block(1, 0, "Nasabah: Budi Contoh"), make_block(1, 1, "No. Rekening: 123-456-7890")]
pages = [{"page": 1, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 2}]
make_job(Path(sys.argv[1]), pages=pages, blocks=blocks, job_id="0123456789abcdef")
"""
_CHECK = """
import sys
from analyze_document_axi import cli
from analyze_document_axi.commands import COMMANDS
COMMANDS["redact"] = "analyze_document_axi.commands.redact"
status = cli.run(["redact", "0123456789abcdef"])
print("LOADED", [m for m in ("pymupdf", "torch", "transformers") if m in sys.modules])
sys.exit(status)
"""


def test_redact_without_pdf_out_loads_no_pdf_or_model_library(tmp_path: Path) -> None:
    home = tmp_path / "home"
    tests_dir = str(Path(__file__).parent)
    # `helpers` imports pymupdf, so the job is built by one interpreter and the command runs in a
    # second one that never imports it; the original PDF path never existed.
    subprocess.run([sys.executable, "-I", "-c", _BUILD, str(home), tests_dir], check=True)  # noqa: S603
    env = {**os.environ, "ANALYZE_DOCUMENT_AXI_HOME": str(home)}
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", _CHECK],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "LOADED []" in result.stdout
    assert (home / "jobs" / REDACTED / "manifest.json").is_file()
