# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest

from analyze_document_axi import cli
from analyze_document_axi.contracts import EXTRACT_SCHEMA, Manifest, PageRecord, write_json
from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.store import Job, open_job
from helpers import (
    Picture,
    Text,
    make_job,
    make_pdf,
    make_table_block,
    note_line,
    raised,
    run_cli,
)

PAGE_COUNT = 12
ARTIFACTS = ("manifest.json", "pages.json", "blocks.json", "sections.json")


def _book(path: Path, *, empty_page: int | None = None) -> Path:
    pages: list[list[Text]] = []
    for n in range(1, PAGE_COUNT + 1):
        if n == empty_page:
            pages.append([])
            continue
        runs = [Text(72, 40, "Running header", size=8), Text(200, 620, f"Page {n}", size=8)]
        if n in (1, 5):
            runs.append(Text(72, 100, f"Chapter {n} title", font="hebo", size=18))
        runs += [Text(72, 140 + 14 * i, f"Line {i} on page {n} of the book.") for i in range(6)]
        pages.append(runs)
    return make_pdf(path, pages, toc=[(1, "Chapter 1 title", 1), (1, "Chapter 5 title", 5)])


def _jobs(home: Path) -> list[Path]:
    root = home / "jobs"
    return sorted(root.iterdir()) if root.is_dir() else []


def test_summary_has_every_field(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _book(tmp_path / "book.pdf", empty_page=7)
    code, doc = run_cli(["index", str(pdf)], capsys)
    assert code == 0
    assert list(doc) == [
        "job",
        "file",
        "pages",
        "pages_without_text",
        "blocks",
        "code_blocks",
        "table_blocks",
        "figure_blocks",
        "caption_blocks",
        "footnote_blocks",
        "reference_entries",
        "furniture_blocks",
        "sections",
        "toc_source",
        "reused",
        "seconds",
        "store",
        "help",
    ]
    job = open_job(doc["job"])
    manifest = job.manifest()
    counts = manifest["counts"]
    assert len(doc["job"]) == 16
    assert doc["file"] == "book.pdf"
    assert doc["pages"] == PAGE_COUNT
    assert doc["pages_without_text"] == 1
    assert doc["blocks"] == counts["blocks"] == len(job.blocks())
    assert doc["code_blocks"] == 0
    assert doc["table_blocks"] == counts["table_blocks"] == 0  # a text-only PDF
    assert doc["figure_blocks"] == counts["figure_blocks"] == 0
    assert doc["caption_blocks"] == counts["caption_blocks"] == 0
    assert doc["footnote_blocks"] == counts["footnote_blocks"] == 0
    assert doc["reference_entries"] == counts["reference_entries"] == 0
    assert doc["furniture_blocks"] == 22  # header and page number on 11 pages
    assert doc["sections"] == 2
    assert doc["toc_source"] == "bookmarks"
    assert doc["reused"] is False
    assert isinstance(doc["seconds"], float | int)
    assert doc["store"] == str(job.dir)
    helps = " ".join(doc["help"])
    assert f"toc {doc['job']}" in helps
    assert f"page {doc['job']} --page 1" in helps
    assert f"table {doc['job']}" not in helps  # no table blocks, no table help line
    assert f"figure {doc['job']}" not in helps  # no figure blocks, no figure help line


def test_job_folder_holds_four_files_and_no_pdf(home: Path, tmp_path: Path) -> None:
    pdf = _book(tmp_path / "book.pdf")
    job, manifest, reused = index_pdf(pdf)
    assert reused is False
    assert sorted(p.name for p in job.dir.iterdir()) == sorted(ARTIFACTS)
    assert manifest["status"] == "done"
    assert manifest["extract_schema"] == EXTRACT_SCHEMA
    assert manifest["source"]["name"] == "book.pdf"
    assert manifest["source"]["size_bytes"] == pdf.stat().st_size
    assert job.id == manifest["source"]["sha256"][:16]
    assert len(job.blocks()) == manifest["counts"]["blocks"]
    assert len(job.pages()) == PAGE_COUNT
    assert [s["id"] for s in job.sections()] == ["s1", "s2"]
    assert {b["section"] for b in job.blocks() if not b["furniture"]} <= {"s1", "s2"}


def test_progress_goes_to_stderr_only(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _book(tmp_path / "book.pdf")
    assert cli.run(["index", str(pdf)]) == 0
    captured = capsys.readouterr()
    assert f"{PAGE_COUNT}/{PAGE_COUNT}" in captured.err
    assert "indexing" not in captured.out
    assert captured.out.startswith("job: ")

    assert cli.run(["index", str(pdf)]) == 0  # reused: nothing to report on stderr
    again = capsys.readouterr()
    assert again.err == ""
    assert "reused: true" in again.out


def test_second_index_reuses_without_rewriting(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _book(tmp_path / "book.pdf")
    _, first = run_cli(["index", str(pdf)], capsys)
    job = open_job(first["job"])
    for name in ARTIFACTS:  # push the mtimes into the past so a rewrite would show
        os.utime(job.dir / name, (1_000_000_000, 1_000_000_000))
    before = {name: (job.dir / name).stat().st_mtime_ns for name in ARTIFACTS}

    code, second = run_cli(["index", str(pdf)], capsys)
    assert code == 0
    assert second["reused"] is True
    assert second["job"] == first["job"]
    assert {name: (job.dir / name).stat().st_mtime_ns for name in ARTIFACTS} == before
    assert _jobs(home) == [job.dir]


def test_force_extracts_again_with_identical_blocks(home: Path, tmp_path: Path) -> None:
    pdf = _book(tmp_path / "book.pdf")
    job, first, _ = index_pdf(pdf)
    blocks_before = job.path("blocks").read_bytes()
    sections_before = job.path("sections").read_bytes()
    pages_before = job.path("pages").read_bytes()

    again, second, reused = index_pdf(pdf, force=True)
    assert reused is False
    assert again.id == job.id
    assert again.path("blocks").read_bytes() == blocks_before
    assert again.path("sections").read_bytes() == sections_before
    assert again.path("pages").read_bytes() == pages_before
    assert second["created_at"] >= first["created_at"]


def test_older_extract_schema_is_extracted_again(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _book(tmp_path / "book.pdf")
    job, manifest, _ = index_pdf(pdf)
    blocks_before = job.path("blocks").read_bytes()
    write_json(job.path("manifest"), {**manifest, "extract_schema": EXTRACT_SCHEMA - 1})
    job.path("blocks").write_text("[]", encoding="utf-8")  # proves the files are rewritten

    code, doc = run_cli(["index", str(pdf)], capsys)
    assert code == 0
    assert doc["reused"] is False
    assert job.manifest()["extract_schema"] == EXTRACT_SCHEMA
    assert job.path("blocks").read_bytes() == blocks_before


def test_job_without_manifest_is_extracted_again(home: Path, tmp_path: Path) -> None:
    pdf = _book(tmp_path / "book.pdf")
    job, _, _ = index_pdf(pdf)
    job.path("manifest").unlink()  # an interrupted run
    _, _, reused = index_pdf(pdf)
    assert reused is False
    assert job.manifest()["status"] == "done"


def test_copy_at_another_path_is_the_same_job(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _book(tmp_path / "book.pdf")
    copy = tmp_path / "elsewhere" / "renamed.pdf"
    copy.parent.mkdir()
    shutil.copyfile(pdf, copy)
    _, first = run_cli(["index", str(pdf)], capsys)
    code, second = run_cli(["index", str(copy)], capsys)
    assert code == 0
    assert second["job"] == first["job"]
    assert second["reused"] is True
    assert len(_jobs(home)) == 1


def test_missing_path_is_refused(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["index", str(tmp_path / "nope.pdf")], capsys)
    assert code == 1
    assert "not found" in doc["error"]
    assert doc["help"]
    assert _jobs(home) == []


def test_folder_is_refused(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["index", str(tmp_path)], capsys)
    assert code == 1
    assert "not a file" in doc["error"]
    assert _jobs(home) == []


def test_non_pdf_is_refused(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    junk = tmp_path / "junk.pdf"
    junk.write_bytes(b"this is not a pdf at all" * 20)
    code, doc = run_cli(["index", str(junk)], capsys)
    assert code == 1
    assert "not a readable PDF" in doc["error"]
    assert doc["help"]
    assert _jobs(home) == []


def test_scanned_pdf_is_refused_and_leaves_no_job(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scan = make_pdf(tmp_path / "scan.pdf", [[], [], []])
    code, doc = run_cli(["index", str(scan)], capsys)
    assert code == 1
    assert "no text layer" in doc["error"]
    assert "scanned PDFs are not supported yet" in doc["error"]
    assert doc["help"]
    assert _jobs(home) == []
    assert not (home / "jobs").exists()


def test_password_protected_pdf_is_refused_and_leaves_no_job(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 100), "secret", fontname="helv")
    locked = tmp_path / "locked.pdf"
    locked.write_bytes(
        doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="user", owner_pw="owner")
    )
    doc.close()
    code, out = run_cli(["index", str(locked)], capsys)
    assert code == 1
    assert "password-protected" in out["error"]
    assert out["help"]
    assert _jobs(home) == []


def test_index_help_lists_the_flag(capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["index", "--help"], capsys)
    assert code == 0
    assert "--force" in json.dumps(doc)


def test_index_works_offline_and_never_loads_the_layout_libraries(
    home: Path, tmp_path: Path
) -> None:
    pdf = _book(tmp_path / "book.pdf")
    script = (
        "import socket, sys\n"
        "def blocked(*args, **kwargs):\n"
        "    raise OSError('network access is blocked in this test')\n"
        "socket.socket = blocked\n"
        "socket.create_connection = blocked\n"
        "from analyze_document_axi import cli\n"
        "code = cli.run(['index', sys.argv[1]])\n"
        "assert code == 0, code\n"
        "loaded = [m for m in ('pymupdf.layout', 'pymupdf4llm') if m in sys.modules]\n"
        "assert not loaded, loaded\n"
    )
    env = {**os.environ, "ANALYZE_DOCUMENT_AXI_HOME": str(home)}
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script, str(pdf)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert len(_jobs(home)) == 1


def test_block_ids_do_not_depend_on_the_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf = _book(tmp_path / "book.pdf")
    ids: list[list[str]] = []
    for name in ("first", "second"):
        monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(tmp_path / name))
        job, _, _ = index_pdf(pdf)
        ids.append([b["id"] for b in job.blocks()])
    assert ids[0]
    assert ids[0] == ids[1]


def test_bookmark_without_a_target_is_counted_as_dropped(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = make_pdf(
        tmp_path / "dead.pdf",
        [[Text(72, 100, "Chapter 1 title", font="hebo", size=18), Text(72, 140, "Body text.")]],
        toc=[(1, "Chapter 1 title", 1), (1, "Dead link", -1)],
    )
    code, doc = run_cli(["index", str(pdf)], capsys)
    assert code == 0
    manifest = open_job(doc["job"]).manifest()
    assert manifest["counts"]["dropped_bookmarks"] == 1
    assert doc["toc_source"] == "bookmarks"
    assert doc["sections"] == 1


def test_default_store_is_under_the_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf = _book(tmp_path / "book.pdf")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.delenv("ANALYZE_DOCUMENT_AXI_HOME", raising=False)
    monkeypatch.chdir(work)
    job, _, _ = index_pdf(pdf)
    expected = work / ".analyze-document" / "jobs" / job.id / "manifest.json"
    assert expected.is_file()


def test_index_writes_nothing_outside_the_home_folder(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf = _book(tmp_path / "book.pdf")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    before = set(tmp_path.rglob("*"))
    index_pdf(pdf)
    created = set(tmp_path.rglob("*")) - before
    assert created
    assert all(home in path.parents for path in created)
    assert list(work.iterdir()) == []


def test_toc_on_a_job_folder_without_manifest_points_to_index(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _book(tmp_path / "book.pdf")
    job, _, _ = index_pdf(pdf)
    job.path("manifest").unlink()
    code, doc = run_cli(["toc", job.id], capsys)
    assert code == 1
    assert "error" in doc
    assert any("index" in line for line in doc["help"])


def test_table_blocks_are_counted_and_listed_in_help(
    home: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    table = make_table_block(1, 0, [("Name", "Amount"), ("Alpha", "1,00")], header_rows=1)
    page: PageRecord = {
        "page": 1,
        "label": None,
        "width": 432,
        "height": 648,
        "rotation": 0,
        "blocks": 1,
    }
    job = make_job(home, pages=[page], blocks=[table])

    def fake_index(*_args: object, **_kwargs: object) -> tuple[Job, Manifest, bool]:
        return job, job.manifest(), True

    monkeypatch.setattr(
        "analyze_document_axi.commands.index.index_pdf",
        fake_index,
    )
    code, doc = run_cli(["index", str(tmp_path / "any.pdf")], capsys)
    assert code == 0
    keys = list(doc)
    assert keys[keys.index("code_blocks") + 1] == "table_blocks"
    assert doc["table_blocks"] == 1
    assert len(doc["help"]) <= 4
    assert any(f"table {job.id}" in line for line in doc["help"])


SENTENCE = "The method reads a page once and keeps every block with its box."


def _figure_pdf(path: Path) -> Path:
    """Page 1: text, a picture, its bold caption, text. Page 2: only a picture."""
    runs = [
        Text(72, 80, SENTENCE),
        Text(72, 280, "Figure 1: Overview", font="hebo"),
        Text(72, 400, SENTENCE),
    ]
    pictures = [[Picture(100, 120, 300, 260)], [Picture(100, 120, 300, 260, 200)]]
    return make_pdf(path, [runs, []], images=pictures)


def test_figures_and_captions_are_counted_and_listed_in_help(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["index", str(_figure_pdf(tmp_path / "paper.pdf"))], capsys)
    assert code == 0
    assert (doc["figure_blocks"], doc["caption_blocks"]) == (2, 1)
    assert doc["pages_without_text"] == 1  # a page with only a picture has no text
    assert any(f"figure {doc['job']}" in line for line in doc["help"])


def test_a_caption_never_starts_a_section(home: Path, tmp_path: Path) -> None:
    job, _, _ = index_pdf(_figure_pdf(tmp_path / "paper.pdf"))
    assert [b["kind"] for b in job.blocks() if b["page"] == 1] == [
        "text",
        "figure",
        "caption",
        "text",
    ]
    assert all("Overview" not in s["title"] for s in job.sections())


def test_force_removes_the_crops_and_a_reuse_keeps_them(home: Path, tmp_path: Path) -> None:
    pdf = _figure_pdf(tmp_path / "paper.pdf")
    job, _, _ = index_pdf(pdf)
    crop = job.dir / "figures" / "b0.png"
    crop.parent.mkdir()
    crop.write_bytes(b"png")
    index_pdf(pdf)
    assert crop.is_file()
    index_pdf(pdf, force=True)
    assert not crop.parent.exists()


def test_a_footnote_is_counted_and_linked(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    body = [Text(72, 120 + 14 * i, f"Line {i} of the body text of the page.") for i in range(5)]
    mark = raised(72, 92, "It ends with a claim.", "1", after=" And goes on here.")
    note = note_line(72, 560, "1", "The note text sits at the foot.")
    pdf = make_pdf(tmp_path / "note.pdf", [[*mark, *body, *note]])
    code, doc = run_cli(["index", str(pdf)], capsys)
    assert code == 0
    assert (doc["footnote_blocks"], doc["reference_entries"]) == (1, 0)
    blocks = open_job(doc["job"]).blocks()
    target = next(b for b in blocks if b["kind"] == "footnote")
    links = [link for b in blocks for link in b.get("notes", [])]
    assert links == [{"marker": "1", "target": target["id"], "target_page": 1}]


def test_reference_entries_are_counted(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = [Text(72, 100, "References", font="hebo", size=14)]
    for i, name in enumerate(("Anna Example", "Bodo Sample", "Cora Invented")):
        runs.append(Text(72, 130 + 40 * i, f"{name}. 2020. A made-up title that runs"))
        runs.append(Text(84, 142 + 40 * i, "over to a second, indented line."))
    code, doc = run_cli(["index", str(make_pdf(tmp_path / "refs.pdf", [runs]))], capsys)
    assert code == 0
    assert (doc["footnote_blocks"], doc["reference_entries"]) == (0, 3)
