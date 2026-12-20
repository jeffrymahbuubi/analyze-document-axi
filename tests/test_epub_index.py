"""Indexing an EPUB: extraction, the job on disk, reuse, refusals, the summary, no PDF library."""

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from analyze_document_axi.contracts import (
    EPUB_EXTRACT_SCHEMA,
    EXTRACT_SCHEMA,
    Block,
    CliError,
    doc_info,
    source_format,
)
from analyze_document_axi.epub import extract_epub
from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.store import open_job
from epub_helpers import (
    AES_ALGORITHM,
    encryption_xml,
    make_epub,
    write_zip,
)
from helpers import Text, make_pdf, run_cli

SHA = "cd" * 32


def label_of(block: Block) -> str | None:
    return block.get("loc", {}).get("label")


def words(text: str) -> list[str]:
    return text.split()


ARTIFACTS = ("blocks.json", "manifest.json", "pages.json", "sections.json")

PAGE_LIST = (
    '<nav epub:type="page-list" hidden=""><ol>'
    '<li><a href="ch3.xhtml#x">9</a></li><li><a href="ch3.xhtml#y">10</a></li></ol></nav>'
)
TOC = (
    '<nav epub:type="toc"><ol>'
    '<li><a href="ch1.xhtml">One</a></li><li><a href="ch2.xhtml">Two</a></li>'
    '<li><a href="ch3.xhtml">Three</a></li></ol></nav>'
)
DOCS = {
    "ch1.xhtml": (
        '<h1>One</h1><p>Opening text.</p><span epub:type="pagebreak" title="4" id="p4"/>'
        '<pre>def f():\n    return 1</pre><p hidden="">secret</p>'
    ),
    "ch2.xhtml": "<h1>Two</h1><p>Second chapter.</p>",
    "ch3.xhtml": '<h1>Three</h1><p id="x">Nine.</p><p id="y">Ten.</p>'
    '<p><img src="https://example.com/a.png" alt=""/></p>',
}


def book(path: Path) -> Path:
    return make_epub(path, DOCS, nav=TOC + PAGE_LIST)


def jobs(home: Path) -> list[Path]:
    root = home / "jobs"
    return sorted(root.iterdir()) if root.is_dir() else []


# --- extract_epub --------------------------------------------------------------------------------


def test_pages_follow_the_spine_and_hold_the_document_path(tmp_path: Path) -> None:
    ex = extract_epub(book(tmp_path / "a.epub"), SHA)
    assert [p["page"] for p in ex.pages] == [1, 2, 3]
    assert ex.pages[1] == {
        "page": 2,
        "label": None,
        "width": None,
        "height": None,
        "rotation": 0,
        "blocks": 2,
        "href": "OEBPS/ch2.xhtml",
    }
    pages_of_blocks = [b["page"] for b in ex.blocks]
    assert pages_of_blocks == sorted(pages_of_blocks)
    assert [p["blocks"] for p in ex.pages] == [pages_of_blocks.count(n) for n in (1, 2, 3)]


def test_spine_order_decides_the_page_numbers(tmp_path: Path) -> None:
    docs = {"cover.xhtml": "<p>cover</p>", "ch01.xhtml": "<p>one</p>", "ch02.xhtml": "<p>two</p>"}
    path = make_epub(tmp_path / "a.epub", docs, spine=["ch02.xhtml", "cover.xhtml", "ch01.xhtml"])
    ex = extract_epub(path, SHA)
    assert [(b["text"], b["page"]) for b in ex.blocks] == [("two", 1), ("cover", 2), ("one", 3)]
    assert [p.get("href") for p in ex.pages] == [
        "OEBPS/ch02.xhtml",
        "OEBPS/cover.xhtml",
        "OEBPS/ch01.xhtml",
    ]


def test_a_spine_item_missing_from_the_archive_is_skipped(tmp_path: Path) -> None:
    docs = {"a.xhtml": "<p>a</p>", "c.xhtml": "<p>c</p>"}
    path = make_epub(tmp_path / "a.epub", docs, spine=["a.xhtml", "b.xhtml", "c.xhtml"])
    ex = extract_epub(path, SHA)
    assert [(b["text"], b["page"]) for b in ex.blocks] == [("a", 1), ("c", 2)]
    assert ex.info["page_count"] == 2


def test_progress_ends_with_the_document_count(tmp_path: Path) -> None:
    seen: list[tuple[int, int]] = []
    extract_epub(book(tmp_path / "a.epub"), SHA, lambda done, total: seen.append((done, total)))
    assert seen[-1] == (3, 3)
    assert len(seen) == len(set(seen))


def test_progress_is_optional_and_batched(tmp_path: Path) -> None:
    docs = {f"c{n:03d}.xhtml": f"<p>{n}</p>" for n in range(120)}
    seen: list[tuple[int, int]] = []
    ex = extract_epub(
        make_epub(tmp_path / "a.epub", docs), SHA, lambda done, total: seen.append((done, total))
    )
    assert seen == [(50, 120), (100, 120), (120, 120)]
    assert extract_epub(tmp_path / "a.epub", SHA).blocks == ex.blocks


def test_printed_labels_carry_over_between_documents_and_come_from_the_page_list(
    tmp_path: Path,
) -> None:
    ex = extract_epub(book(tmp_path / "a.epub"), SHA)
    labels = {b["text"]: label_of(b) for b in ex.blocks}
    assert labels["Opening text."] is None
    assert labels["def f():\n    return 1"] == "4"
    assert labels["Two"] == "4"  # carried into the next document
    assert labels["Second chapter."] == "4"
    assert labels["Three"] == "4"
    assert labels["Nine."] == "9"
    assert labels["Ten."] == "10"
    assert ex.page_labels == 3
    assert ex.info["has_page_labels"] is True


def test_no_page_breaks_means_no_labels(tmp_path: Path) -> None:
    ex = extract_epub(make_epub(tmp_path / "a.epub", {"a.xhtml": "<p>x</p>"}), SHA)
    assert ex.page_labels == 0
    assert ex.info["has_page_labels"] is False
    assert all(label_of(b) is None for b in ex.blocks)


def test_hidden_and_remote_resources_are_counted(tmp_path: Path) -> None:
    ex = extract_epub(book(tmp_path / "a.epub"), SHA)
    assert (ex.hidden, ex.remote) == (1, 1)
    assert not any("secret" in b["text"] for b in ex.blocks)
    assert not any(b["kind"] == "figure" for b in ex.blocks)


def test_info_holds_the_package_facts(tmp_path: Path) -> None:
    ex = extract_epub(book(tmp_path / "a.epub"), SHA)
    assert ex.info == {
        "version": "3.0",
        "page_count": 3,
        "title": "Test Book",
        "author": "A. Writer",
        "language": "en",
        "has_nav": True,
        "has_ncx": False,
        "has_page_labels": True,
    }
    assert (ex.toc_source, [s["title"] for s in ex.sections]) == ("nav", ["One", "Two", "Three"])


def test_block_ids_are_unique_and_stable(tmp_path: Path) -> None:
    path = book(tmp_path / "a.epub")
    first, second = extract_epub(path, SHA), extract_epub(path, SHA)
    ids = [b["id"] for b in first.blocks]
    assert len(set(ids)) == len(ids)
    assert ids == [b["id"] for b in second.blocks]
    assert [b["id"] for b in extract_epub(path, "ef" * 32).blocks] != ids


# --- index_pdf on an EPUB ------------------------------------------------------------------------


def test_index_stores_four_files_and_no_copy_of_the_book(home: Path, tmp_path: Path) -> None:
    job, manifest, reused = index_pdf(book(tmp_path / "book.epub"))
    assert reused is False
    assert sorted(p.name for p in job.dir.iterdir()) == list(ARTIFACTS)
    assert manifest["status"] == "done"
    assert source_format(manifest) == "epub"
    assert manifest["extract_schema"] == EPUB_EXTRACT_SCHEMA == 1
    assert doc_info(manifest)["page_count"] == 3
    assert "pdf" not in manifest
    assert "epub" in manifest
    assert manifest["extractor"]["name"] == "stdlib"
    assert job.id == manifest["source"]["sha256"][:16]
    assert manifest["source"]["name"] == "book.epub"
    assert len(job.blocks()) == manifest["counts"]["blocks"]
    assert len(job.pages()) == 3
    assert [s["id"] for s in job.sections()] == ["s1", "s2", "s3"]


def test_manifest_counts_hold_the_pdf_keys_and_the_epub_keys(home: Path, tmp_path: Path) -> None:
    _, manifest, _ = index_pdf(book(tmp_path / "book.epub"))
    counts = manifest["counts"]
    assert list(counts) == words(
        "pages_without_text blocks code_blocks table_blocks figure_blocks caption_blocks "
        "furniture_blocks sections dropped_bookmarks page_labels hidden_elements "
        "remote_resources"
    )
    assert counts["code_blocks"] == 1
    assert counts["furniture_blocks"] == 0
    assert counts["page_labels"] == 3
    assert (counts["hidden_elements"], counts["remote_resources"]) == (1, 1)


def test_the_format_comes_from_the_content_not_the_name(home: Path, tmp_path: Path) -> None:
    epub = book(tmp_path / "book.epub")
    renamed = tmp_path / "book.zip"
    renamed.write_bytes(epub.read_bytes())
    first, _, _ = index_pdf(epub)
    second, manifest, reused = index_pdf(renamed)
    assert second.id == first.id
    assert reused is True
    assert source_format(manifest) == "epub"


def test_the_second_run_reuses_the_job_and_rewrites_nothing(home: Path, tmp_path: Path) -> None:
    path = book(tmp_path / "book.epub")
    job, _, _ = index_pdf(path)
    before = {p.name: p.stat().st_mtime_ns for p in job.dir.iterdir()}
    again, manifest, reused = index_pdf(path)
    assert reused is True
    assert again.id == job.id
    assert source_format(manifest) == "epub"
    assert {p.name: p.stat().st_mtime_ns for p in again.dir.iterdir()} == before


def test_force_gives_equal_block_ids(home: Path, tmp_path: Path) -> None:
    path = book(tmp_path / "book.epub")
    job, _, _ = index_pdf(path)
    ids = [b["id"] for b in job.blocks()]
    sections = job.sections()
    forced, _, reused = index_pdf(path, force=True)
    assert reused is False
    assert [b["id"] for b in forced.blocks()] == ids
    assert forced.sections() == sections


def test_an_epub_job_of_an_older_extraction_is_not_reused(home: Path, tmp_path: Path) -> None:
    path = book(tmp_path / "book.epub")
    job, manifest, _ = index_pdf(path)
    stale = {**manifest, "extract_schema": EPUB_EXTRACT_SCHEMA + 1}
    job.path("manifest").write_text(json.dumps(stale), encoding="utf-8")
    _, _, reused = index_pdf(path)
    assert reused is False


# --- refusals leave no job -----------------------------------------------------------------------


def test_an_office_file_is_refused_with_no_job(home: Path, tmp_path: Path) -> None:
    docx = write_zip(tmp_path / "report.docx", [("[Content_Types].xml", b"<x/>"), ("a", b"b")])
    with pytest.raises(CliError, match="not an EPUB"):
        index_pdf(docx)
    assert jobs(home) == []


def test_a_truncated_zip_is_refused_with_no_job(home: Path, tmp_path: Path) -> None:
    broken = tmp_path / "broken.epub"
    broken.write_bytes(book(tmp_path / "ok.epub").read_bytes()[:200])
    with pytest.raises(CliError, match="not an EPUB"):
        index_pdf(broken)
    assert jobs(home) == []


def test_drm_is_refused_with_no_job(home: Path, tmp_path: Path) -> None:
    drm = encryption_xml([("OEBPS/ch1.xhtml", AES_ALGORITHM)])
    path = make_epub(tmp_path / "a.epub", {"ch1.xhtml": "<p>x</p>"}, encryption=drm)
    with pytest.raises(CliError, match="DRM"):
        index_pdf(path)
    assert jobs(home) == []


def test_an_entity_declaration_is_refused_with_no_job(home: Path, tmp_path: Path) -> None:
    opf = (
        '<?xml version="1.0"?><!DOCTYPE package [<!ENTITY a "aaaa">]>'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0"><manifest/><spine/></package>'
    )
    path = make_epub(tmp_path / "a.epub", {"a.xhtml": "<p>x</p>"}, opf=opf)
    with pytest.raises(CliError, match="entity"):
        index_pdf(path)
    assert jobs(home) == []


def test_a_missing_package_document_is_refused_with_no_job(home: Path, tmp_path: Path) -> None:
    path = write_zip(
        tmp_path / "a.epub",
        [
            ("mimetype", b"application/epub+zip"),
            (
                "META-INF/container.xml",
                b'<?xml version="1.0"?><container version="1.0" '
                b'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                b'<rootfile full-path="OEBPS/content.opf" media-type="x"/></rootfiles></container>',
            ),
        ],
    )
    with pytest.raises(CliError, match=r"OEBPS/content\.opf"):
        index_pdf(path)
    assert jobs(home) == []


def test_plain_text_is_still_refused_as_no_pdf(home: Path, tmp_path: Path) -> None:
    notes = tmp_path / "notes.txt"
    notes.write_text("hello", encoding="utf-8")
    with pytest.raises(CliError, match="not a readable PDF"):
        index_pdf(notes)
    assert jobs(home) == []


def test_a_missing_file_help_names_both_formats(home: Path, tmp_path: Path) -> None:
    with pytest.raises(CliError) as info:
        index_pdf(tmp_path / "nope.epub")
    assert "PDF or EPUB" in info.value.help[0]


# --- PDF jobs are not affected -------------------------------------------------------------------


def _pdf(path: Path) -> Path:
    return make_pdf(path, [[Text(72, 100, "Chapter 1 title", font="hebo", size=18)]])


def test_a_pdf_manifest_has_no_format_and_is_reused(home: Path, tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "a.pdf")
    job, manifest, _ = index_pdf(pdf)
    assert "format" not in manifest
    assert "epub" not in manifest
    assert manifest["extract_schema"] == EXTRACT_SCHEMA == 11
    assert list(manifest)[:10] == words(
        "schema extract_schema tool_version job status created_at seconds source pdf extractor"
    )
    again, _, reused = index_pdf(pdf)
    assert (again.id, reused) == (job.id, True)


def test_a_pdf_job_written_before_this_change_is_reused(home: Path, tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "a.pdf")
    job, manifest, _ = index_pdf(pdf)
    older = {k: v for k, v in manifest.items() if k != "format"}
    job.path("manifest").write_text(json.dumps(older), encoding="utf-8")
    _, _, reused = index_pdf(pdf)
    assert reused is True
    assert open_job(job.id).manifest()["extract_schema"] == EXTRACT_SCHEMA


# --- no network, no PDF library ------------------------------------------------------------------


def test_indexing_an_epub_opens_no_socket(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("indexing opened a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    job, manifest, _ = index_pdf(book(tmp_path / "book.epub"))
    assert manifest["counts"]["remote_resources"] == 1
    assert job.id


def test_indexing_an_epub_never_loads_the_pdf_library(home: Path, tmp_path: Path) -> None:
    path = book(tmp_path / "book.epub")
    script = (
        "import socket, sys\n"
        "def blocked(*args, **kwargs):\n"
        "    raise OSError('network access is blocked in this test')\n"
        "socket.socket = blocked\n"
        "socket.create_connection = blocked\n"
        "from analyze_document_axi import cli\n"
        "code = cli.run(['index', sys.argv[1]])\n"
        "assert code == 0, code\n"
        "loaded = [m for m in sys.modules if m.split('.')[0] in ('pymupdf', 'fitz', 'lxml')]\n"
        "assert not loaded, loaded\n"
    )
    env = {**os.environ, "ANALYZE_DOCUMENT_AXI_HOME": str(home)}
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script, str(path)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert len(jobs(home)) == 1


# --- the command ---------------------------------------------------------------------------------


EPUB_KEYS = words(
    "job file format pages pages_without_text blocks code_blocks table_blocks figure_blocks "
    "caption_blocks footnote_blocks reference_entries furniture_blocks sections toc_source "
    "page_labels hidden_elements remote_resources reused seconds store help"
)


def test_the_epub_summary_has_every_field_in_order(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["index", str(book(tmp_path / "book.epub"))], capsys)
    assert code == 0
    assert list(doc) == EPUB_KEYS
    job = open_job(doc["job"])
    counts = job.manifest()["counts"]
    assert doc["format"] == "epub"
    assert doc["file"] == "book.epub"
    assert doc["pages"] == 3
    assert doc["blocks"] == counts["blocks"] == len(job.blocks())
    assert doc["code_blocks"] == 1
    assert doc["furniture_blocks"] == 0
    assert doc["sections"] == 3
    assert doc["toc_source"] == "nav"
    assert (doc["page_labels"], doc["hidden_elements"], doc["remote_resources"]) == (3, 1, 1)
    assert doc["reused"] is False
    assert doc["store"] == str(job.dir)
    helps = " ".join(doc["help"])
    assert f"toc {doc['job']}" in helps
    assert f"page {doc['job']} --page 1" in helps


def test_the_second_run_prints_reused_true(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = book(tmp_path / "book.epub")
    run_cli(["index", str(path)], capsys)
    code, doc = run_cli(["index", str(path)], capsys)
    assert code == 0
    assert doc["reused"] is True
    assert list(doc) == EPUB_KEYS
    assert any("index <file> --force" in line for line in doc["help"])


EXTRA_KEYS = ("format", "page_labels", "hidden_elements", "remote_resources")


def test_a_pdf_summary_keeps_its_keys(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["index", str(_pdf(tmp_path / "a.pdf"))], capsys)
    assert code == 0
    assert list(doc) == [key for key in EPUB_KEYS if key not in EXTRA_KEYS]
    run_cli(["index", str(tmp_path / "a.pdf")], capsys)
    _, again = run_cli(["index", str(tmp_path / "a.pdf")], capsys)
    assert any("index <pdf> --force" in line for line in again["help"])


def test_figure_and_table_help_lines_appear_for_an_epub(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = "<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>"
    image = b"\x89PNG\r\n\x1a\n"
    path = make_epub(
        tmp_path / "a.epub",
        {"a.xhtml": f'{table}<figure><img src="images/p.png" alt=""/></figure>'},
        files={"OEBPS/images/p.png": image},
    )
    code, doc = run_cli(["index", str(path)], capsys)
    assert code == 0
    assert (doc["table_blocks"], doc["figure_blocks"]) == (1, 1)
    helps = " ".join(doc["help"])
    assert f"table {doc['job']}" in helps
    assert f"figure {doc['job']}" in helps


def test_index_help_names_both_formats(capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["index", "--help"], capsys)
    assert code == 0
    text = json.dumps(doc)
    assert "PDF" in text
    assert "EPUB" in text


def test_a_refused_epub_exits_one_with_the_reason(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    docx = write_zip(tmp_path / "report.docx", [("word/document.xml", b"<x/>")])
    code, doc = run_cli(["index", str(docx)], capsys)
    assert code == 1
    assert "not an EPUB" in doc["error"]
    assert jobs(home) == []
