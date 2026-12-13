"""Lookups, export and `figure --image` on a redacted job (add-redaction, U4).

The four dev fixtures are indexed, redacted by the rules and then read through the commands that
an agent would use. Only the labelled gold values must be gone: that is what the rules promise.
"""

import json
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import Block, CliError, PageRecord, doc_info
from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.redact.apply import strings_of
from analyze_document_axi.redact.leak import measure
from analyze_document_axi.redact.types import Entity, EntityType
from analyze_document_axi.store import Job, open_job
from helpers import make_block, make_caption_block, make_figure_block, make_job
from redaction_fixtures import Fixture, dev_fixtures, fixture_pdf, gold_values

FIXTURES = dev_fixtures()
IDS = [f.name for f in FIXTURES]
WIDE = ["--max-tokens", "20000"]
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
def _commands_registered(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setitem(COMMANDS, "redact", "analyze_document_axi.commands.redact")
    monkeypatch.setitem(COMMANDS, "export", "analyze_document_axi.commands.export")


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, Any]:
    code = cli.run(argv)
    raw = capsys.readouterr().out
    return code, raw, toon_format.loads(raw.strip())


def _redact(
    fixture: Fixture, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> tuple[Job, Job]:
    """Index and redact a dev fixture; returns the source job and the redacted job."""
    source, _, _ = index_pdf(fixture_pdf(tmp_path / "pdf", fixture))
    capsys.readouterr()
    code, _, data = _run(["redact", source.id], capsys)
    assert code == 0
    return source, open_job(data["redacted_job"])


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _labelled(fixture: Fixture) -> list[tuple[EntityType, str]]:
    held = {(g.type, g.value) for g in fixture.gold if g.labelled}
    return [pair for pair in gold_values(fixture) if pair in held]


# --- every lookup shows placeholders only ------------------------------------------------------


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_search_finds_no_labelled_original(
    fixture: Fixture, home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, redacted = _redact(fixture, tmp_path, capsys)
    for _, value in _labelled(fixture):
        _, _, data = _run(["search", redacted.id, value], capsys)
        assert "hits" not in data, value
        assert data["message"].startswith("0 matches")
        assert source.id != redacted.id
    _, _, control = _run(["search", source.id, _labelled(fixture)[0][1]], capsys)
    assert "hits" in control  # the same search finds it in the source job


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_search_finds_the_placeholder_with_the_citations_of_the_source(
    fixture: Fixture, home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, redacted = _redact(fixture, tmp_path, capsys)
    code, _, data = _run(["search", redacted.id, "<PERSON_1>"], capsys)
    assert code == 0 and "hits" in data
    source_ids = {b["id"] for b in source.blocks()}
    assert all(row["id"] in source_ids for row in data["hits"])


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_every_lookup_prints_placeholders_only(
    fixture: Fixture, home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, redacted = _redact(fixture, tmp_path, capsys)
    argvs = [["toc", redacted.id], ["table", redacted.id], ["figure", redacted.id]]
    argvs += [["page", redacted.id, "--page", str(p["page"])] for p in redacted.pages()]
    argvs += [["section", redacted.id, s["id"]] for s in redacted.sections()]
    argvs += [["table", redacted.id, b["id"]] for b in redacted.blocks() if b["kind"] == "table"]
    outputs: list[str] = []
    for argv in argvs:
        code, raw, _ = _run([*argv, *WIDE], capsys)
        assert code == 0, argv
        outputs.append(raw)
    assert any("<PERSON_1>" in raw for raw in outputs)
    leaks = measure(
        [*outputs, *strings_of(redacted.blocks(), redacted.sections())], _labelled(fixture)
    )
    assert leaks.complete == 0


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_the_export_of_a_redacted_job_holds_no_labelled_value(
    fixture: Fixture, home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, redacted = _redact(fixture, tmp_path, capsys)
    out = tmp_path / "pack"
    code, _, _ = _run(["export", redacted.id, "--out", str(out)], capsys)
    assert code == 0
    files = sorted(p for p in out.rglob("*") if p.is_file())
    assert [p.name for p in files if p.name == "index.md"]
    texts = [p.read_text(encoding="utf-8") for p in files]
    assert measure(texts, _labelled(fixture)).complete == 0
    assert any("<PERSON_1>" in text for text in texts)
    pack = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert pack["source"]["name"].startswith("redacted-") and pack["source"]["sha256"] == ""


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_the_manifest_holds_no_source_path_sha_title_or_author(
    fixture: Fixture, home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, redacted = _redact(fixture, tmp_path, capsys)
    original = source.manifest()
    holder = next(g.value for g in fixture.gold if g.type == "PERSON")
    assert doc_info(original)["author"] == holder  # the fixture carries it
    manifest = redacted.manifest()
    assert manifest["source"]["path"] == "" and manifest["source"]["sha256"] == ""
    assert doc_info(manifest)["title"] is None and doc_info(manifest)["author"] is None
    text = (redacted.dir / "manifest.json").read_text(encoding="utf-8")
    for secret in (original["source"]["path"], original["source"]["sha256"], fixture.name, holder):
        assert secret not in text
    for file in redacted.dir.iterdir():
        assert original["source"]["sha256"] not in file.read_text(encoding="utf-8")


@pytest.mark.parametrize("fixture", FIXTURES[:1], ids=IDS[:1])
def test_redact_and_every_lookup_work_after_the_pdf_was_removed(
    fixture: Fixture, home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = fixture_pdf(tmp_path / "pdf", fixture)
    source, _, _ = index_pdf(pdf)
    capsys.readouterr()
    pdf.unlink()
    code, _, data = _run(["redact", source.id], capsys)
    assert code == 0 and data["detectors"] == "rules"
    assert _run(["page", data["redacted_job"], "--page", "1"], capsys)[0] == 0


def test_the_source_job_gains_the_map_and_nothing_else(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = fixture_pdf(tmp_path / "pdf", FIXTURES[0])
    source, _, _ = index_pdf(pdf)
    before = {p.name: p.read_bytes() for p in source.dir.iterdir()}
    capsys.readouterr()
    _run(["redact", source.id], capsys)
    after = {p.name: p.read_bytes() for p in source.dir.iterdir()}
    assert {k: v for k, v in after.items() if k != "redaction.json"} == before
    assert "redaction.json" in after


# --- the pack of a redacted job says so --------------------------------------------------------


def _small_job(home: Path) -> Job:
    blocks = [
        make_block(1, 0, "Laporan", kind="heading"),
        make_block(1, 1, "Nasabah: Budi Contoh"),
        make_block(1, 2, "No. Rekening: 123-456-7890"),
    ]
    pages: list[PageRecord] = [
        {"page": 1, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 3}
    ]
    return make_job(home, pages=pages, blocks=blocks, job_id="0123456789abcdef")


def test_the_pack_of_a_redacted_job_has_a_redacted_copy_line(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _small_job(home)
    _, _, data = _run(["redact", "0123"], capsys)
    out = tmp_path / "pack"
    assert _run(["export", data["redacted_job"], "--out", str(out)], capsys)[0] == 0
    lines = (out / "index.md").read_text(encoding="utf-8").splitlines()
    copy = [line for line in lines if line.startswith("- Redacted copy:")]
    assert len(copy) == 1
    assert "placeholders such as <PERSON_1>" in copy[0]
    assert "the same placeholder is the same value" in copy[0]
    assert "Detectors: rules." in copy[0]
    assert "Not checked: names and addresses without a label" in copy[0]
    assert copy[0].endswith("kept by design.")
    assert (
        lines.index(copy[0])
        == next(i for i, line in enumerate(lines) if line.startswith("- Left out:")) + 1
    )


def test_the_pack_of_an_ordinary_job_has_no_such_line(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = _small_job(home)
    out = tmp_path / "pack"
    assert _run(["export", job.id, "--out", str(out)], capsys)[0] == 0
    assert "Redacted copy" not in (out / "index.md").read_text(encoding="utf-8")


# --- no figure crop from a redacted job --------------------------------------------------------


def _figure_job(home: Path) -> tuple[Job, Block]:
    logo = make_figure_block(1, 1, bbox=(72, 100, 172, 150), name="Figure 1")
    caption = make_caption_block(
        1, 2, "Figure 1: Logo", name="Figure 1", number="1", target=logo["id"], target_page=1
    )
    info = logo.get("figure")
    assert info is not None
    info["caption"], info["caption_page"] = caption["id"], 1
    blocks = [make_block(1, 0, "Nasabah: Budi Contoh"), logo, caption]
    pages: list[PageRecord] = [
        {"page": 1, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 3}
    ]
    return make_job(home, pages=pages, blocks=blocks, job_id="0123456789abcdef"), logo


def test_a_crop_of_a_redacted_job_is_refused(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source, logo = _figure_job(home)
    _, _, data = _run(["redact", source.id], capsys)
    redacted = data["redacted_job"]

    def opened(*_: object) -> None:
        raise AssertionError("the original PDF must not be opened")

    monkeypatch.setattr("analyze_document_axi.pdf.reader.render_region", opened)
    code, _, shown = _run(["figure", redacted, logo["id"], "--image"], capsys)
    assert code == 1
    assert "redacted" in shown["error"]
    assert f"redact {source.id} --pdf-out <file>.pdf" in shown["help"][0]
    assert not list(home.rglob("*.png"))
    assert not (home / "jobs" / redacted / "figures").exists()


def test_a_crop_of_the_source_job_still_gets_past_the_redaction_check(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, logo = _figure_job(home)
    _run(["redact", source.id], capsys)
    code, _, shown = _run(["figure", source.id, logo["id"], "--image"], capsys)
    assert code == 1 and "the PDF is not at" in shown["error"]  # the file never existed


def test_the_figure_list_of_a_redacted_job_works(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, logo = _figure_job(home)
    _, _, data = _run(["redact", source.id], capsys)
    code, _, listed = _run(["figure", data["redacted_job"]], capsys)
    assert code == 0
    row = listed["figures"][0]
    assert row["id"] == logo["id"] and row["page"] == 1 and row["size"] == "100x50"
    code, _, one = _run(["figure", data["redacted_job"], logo["id"]], capsys)
    assert code == 0 and one["page"] == 1 and one["size"] == "100x50"


# --- the redacted PDF through the command (a fake writer stands in for it) ---------------------


class _Writer:
    """Records its call, writes a small file at `out` and returns the `pdf` fields."""

    def __init__(self) -> None:
        self.calls: list[tuple[Path, Path, int, int, int]] = []

    def __call__(
        self,
        source: Path,
        out: Path,
        pages: Sequence[PageRecord],
        blocks: Sequence[Block],
        entities: Sequence[Entity],
    ) -> dict[str, Any]:
        self.calls.append((source, out, len(pages), len(blocks), len(entities)))
        out.write_bytes(b"%PDF-fake")
        return dict(reversed(list(PDF_FIELDS.items())))  # keys in any order


@pytest.fixture
def statement_job(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Any:
    job, _, _ = index_pdf(fixture_pdf(tmp_path / "pdf", dev_fixtures()[0]))
    capsys.readouterr()
    return job


def test_a_redacted_pdf_is_written_and_reported(
    statement_job: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    writer = _Writer()
    monkeypatch.setattr("analyze_document_axi.redact.pdf_out.write_redacted_pdf", writer)
    out = tmp_path / "result" / "out.pdf"
    code, _, data = _run(["redact", statement_job.id, "--pdf-out", str(out)], capsys)
    assert code == 0
    assert list(data["pdf"]) == list(PDF_FIELDS)  # the frozen order
    assert data["pdf"]["verify"].startswith("0 of 7 values found")
    assert list(data).index("pdf") == list(data).index("map") + 1
    assert out.read_bytes() == b"%PDF-fake"
    source, written, pages, blocks, entities = writer.calls[0]
    assert source == Path(statement_job.manifest()["source"]["path"])
    assert written == out and pages == 2 and entities == data["entities"]
    assert blocks == len(statement_job.blocks())
    assert not any("--pdf-out" in line for line in data["help"])


def test_a_failing_pdf_writer_leaves_the_store_unchanged(
    statement_job: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail(*_: object) -> dict[str, Any]:
        raise CliError("the redacted PDF failed its check: 1 of 7 values found")

    monkeypatch.setattr("analyze_document_axi.redact.pdf_out.write_redacted_pdf", fail)
    before = _tree(statement_job.dir.parent.parent)
    code, _, data = _run(["redact", statement_job.id, "--pdf-out", str(tmp_path / "o.pdf")], capsys)
    assert code == 1 and "failed its check" in data["error"]
    assert _tree(statement_job.dir.parent.parent) == before
    assert not (statement_job.dir / "redaction.json").exists()


def test_an_existing_output_file_needs_force(
    statement_job: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    writer = _Writer()
    monkeypatch.setattr("analyze_document_axi.redact.pdf_out.write_redacted_pdf", writer)
    out = tmp_path / "out.pdf"
    out.write_bytes(b"mine")
    code, _, data = _run(["redact", statement_job.id, "--pdf-out", str(out)], capsys)
    assert code == 1 and out.read_bytes() == b"mine" and not writer.calls
    assert "--force" in data["help"][0] and f"redact {statement_job.id}" in data["help"][0]
    assert not (statement_job.dir / "redaction.json").exists()
    code, _, _ = _run(["redact", statement_job.id, "--pdf-out", str(out), "--force"], capsys)
    assert code == 0 and out.read_bytes() == b"%PDF-fake"


def test_the_redacted_pdf_needs_the_original(
    statement_job: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    writer = _Writer()
    monkeypatch.setattr("analyze_document_axi.redact.pdf_out.write_redacted_pdf", writer)
    source = Path(statement_job.manifest()["source"]["path"])
    moved = tmp_path / "moved.pdf"
    shutil.move(source, moved)
    out = tmp_path / "out.pdf"
    code, _, data = _run(["redact", statement_job.id, "--pdf-out", str(out)], capsys)
    assert code == 1 and "--pdf <path>" in data["help"][0] and not writer.calls
    assert not out.exists()
    assert not (statement_job.dir / "redaction.json").exists()
    code, _, _ = _run(
        ["redact", statement_job.id, "--pdf-out", str(out), "--pdf", str(moved)], capsys
    )
    assert code == 0 and writer.calls[0][0] == moved


def test_another_file_at_the_stored_path_is_refused(
    statement_job: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    writer = _Writer()
    monkeypatch.setattr("analyze_document_axi.redact.pdf_out.write_redacted_pdf", writer)
    Path(statement_job.manifest()["source"]["path"]).write_bytes(b"%PDF-1.4 something else")
    out = tmp_path / "out.pdf"
    code, _, data = _run(["redact", statement_job.id, "--pdf-out", str(out)], capsys)
    assert code == 1 and "differs from the indexed one" in data["error"]
    assert "--pdf <path>" in data["help"][0] and not writer.calls and not out.exists()
