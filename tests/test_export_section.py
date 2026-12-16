"""`export --section` end to end through the CLI: repeat runs, folder content, manifest, EPUB and
redacted jobs. Invented documents only."""

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import Block, PageRecord, Section
from analyze_document_axi.pack.render import CITATION
from analyze_document_axi.store import open_job
from epub_helpers import make_epub
from helpers import make_block, make_job, run_cli

JOB = "0123456789abcdef"
EMAIL = "jane.sample@example.com"
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256))


@pytest.fixture(autouse=True)
def _export_registered(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setitem(COMMANDS, "export", "analyze_document_axi.commands.export")


def _pdf_job(home: Path) -> None:
    """Three chapters on three pages; chapter two has a running header and a subsection."""
    pages: list[PageRecord] = [
        {"page": n, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 1}
        for n in (1, 2, 3)
    ]
    blocks: list[Block] = [
        make_block(1, 0, "Chapter One", kind="heading"),
        make_block(1, 1, "invented words " * 40),
        make_block(2, 0, "Chapter Two", kind="heading"),
        make_block(2, 1, "Running head", furniture="header"),
        make_block(2, 2, "More invented words " * 40),
        make_block(2, 3, "Details", kind="heading"),
        make_block(2, 4, "Detail text."),
        make_block(3, 0, "Chapter Three", kind="heading"),
        make_block(3, 1, "Closing words."),
    ]

    def section(n: int, level: int, parent: int | None, start: int, end: int, page: int) -> Section:
        return {
            "id": f"s{n}",
            "level": level,
            "title": ["Chapter One", "Chapter Two", "Details", "Chapter Three"][n - 1],
            "parent": None if parent is None else f"s{parent}",
            "page": page,
            "label": None,
            "source": "bookmark",
            "anchor": "matched",
            "start": start,
            "end": end,
        }

    sections = [
        section(1, 1, None, 0, 2, 1),
        section(2, 1, None, 2, 7, 2),
        section(3, 2, 2, 5, 7, 2),
        section(4, 1, None, 7, 9, 3),
    ]
    make_job(home, pages=pages, blocks=blocks, sections=sections, toc_source="bookmarks")


def _tree(path: Path) -> dict[str, tuple[bytes, int]]:
    return {
        p.relative_to(path).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in sorted(path.rglob("*"))
        if p.is_file()
    }


def test_second_run_is_up_to_date_and_touches_nothing(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _pdf_job(home)
    out = tmp_path / "s2"
    argv = ["export", JOB, "--out", str(out), "--section", "s2"]
    assert run_cli(argv, capsys)[0] == 0
    for path in out.rglob("*"):
        if path.is_file():
            os.utime(path, (1_000_000_000, 1_000_000_000))
    before = _tree(out)
    code, doc = run_cli(argv, capsys)
    assert code == 0
    assert doc["status"] == "already up to date" and doc["written"] == 0 and doc["removed"] == 0
    assert _tree(out) == before


def test_the_folder_holds_only_index_manifest_and_parts(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _pdf_job(home)
    out = tmp_path / "s2"
    code, doc = run_cli(["export", JOB, "--out", str(out), "--section", "s2"], capsys)
    assert code == 0
    names = sorted(_tree(out))
    assert names == ["index.md", "manifest.json", "parts/001.md"]
    assert doc["parts"] == 1 and doc["blocks"] == 4  # Chapter Two, its text, Details and its text
    assert doc["hidden_furniture"] == 1


def test_manifest_holds_the_section_and_matching_hashes(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _pdf_job(home)
    out = tmp_path / "s2"
    code, doc = run_cli(["export", JOB, "--out", str(out), "--section", "S2"], capsys)
    assert code == 0
    manifest: dict[str, Any] = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["section"] == {"id": "s2", "title": "Chapter Two", "level": 1, "pages": [2, 2]}
    assert list(manifest).index("section") == list(manifest).index("source") + 1
    assert manifest["schema"] == "analyze-document-axi/export/v1"
    assert manifest["source"]["name"] == "book.pdf" and manifest["source"]["pages"] == 3
    assert manifest["counts"]["blocks"] == doc["blocks"] == 4
    assert sorted(manifest["files"]) == ["index.md", "parts/001.md"]
    for path, digest in manifest["files"].items():
        assert hashlib.sha256((out / path).read_bytes()).hexdigest() == digest


def test_a_whole_pack_and_a_section_pack_of_one_job_have_different_folders_only(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _pdf_job(home)
    whole, one = tmp_path / "whole", tmp_path / "one"
    assert run_cli(["export", JOB, "--out", str(whole)], capsys)[0] == 0
    assert run_cli(["export", JOB, "--out", str(one), "--section", "s1"], capsys)[0] == 0
    assert "section" not in json.loads((whole / "manifest.json").read_text(encoding="utf-8"))
    assert "Chapter Two" not in (one / "parts" / "001.md").read_text(encoding="utf-8")
    assert "Chapter Two" in (whole / "parts" / "001.md").read_text(encoding="utf-8")


# --- EPUB and redacted jobs ----------------------------------------------------------------------


def _epub(tmp_path: Path, capsys: pytest.CaptureFixture[str], *, nav: str | None = None) -> str:
    docs = {
        "a.xhtml": (
            f"<h1>Contact</h1><p>Email: {EMAIL}</p><p>Plain text.</p>"
            "<table><thead><tr><th>Tool</th><th>Use</th></tr></thead>"
            "<tbody><tr><td>Alpha</td><td>first</td></tr></tbody></table>"
            '<figure><img src="images/a.png" alt=""/><figcaption>Figure 1-1. A cover</figcaption>'
            "</figure>"
        ),
        "b.xhtml": f"<h1>More</h1><p>Write to {EMAIL} again.</p>",
    }
    path = make_epub(tmp_path / "book.epub", docs, nav=nav, files={"OEBPS/images/a.png": PNG})
    code, doc = run_cli(["index", str(path)], capsys)
    assert code == 0
    return str(doc["job"])


def _pack(out: Path) -> dict[str, str]:
    return {name: (out / name).read_text(encoding="utf-8") for name in _tree(out)}


def test_epub_section_pack_has_the_source_line_and_a_citation_before_every_block(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = _epub(tmp_path, capsys)
    out = tmp_path / "pack"
    code, doc = run_cli(["export", job, "--out", str(out), "--section", "s1"], capsys)
    assert code == 0 and doc["section"] == "s1"
    pack = _pack(out)
    index = pack["index.md"]
    assert "- Source: EPUB with 2 content documents" in index
    assert "- Pages:" not in index
    assert "- Section: s1 Chapter 1 (level 1, pages 1" in index
    assert index.startswith("# Source pack: book.epub, section s1\n")
    in_section = [b for b in open_job(job).blocks() if b["page"] == 1 and not b["furniture"]]
    parts = pack["parts/001.md"]
    leads = [ln for ln in parts.splitlines() if ln.startswith("[p")]
    assert len(leads) == len(in_section) == doc["citations"]
    found = [CITATION.match(ln) for ln in leads]
    assert [m.group(2) for m in found if m is not None] == [b["id"] for b in in_section]
    assert "Write to" not in parts  # the second content document is another section


def test_redacted_section_pack_holds_no_detected_value_and_a_placeholder_title(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    nav = (
        '<nav epub:type="toc"><ol>'
        f'<li><a href="a.xhtml">Contact {EMAIL}</a></li><li><a href="b.xhtml">More</a></li>'
        "</ol></nav>"
    )
    job = _epub(tmp_path, capsys, nav=nav)
    code, red = run_cli(["redact", job], capsys)
    assert code == 0
    target = str(red["redacted_job"])
    out = tmp_path / "pack"
    code, doc = run_cli(["export", target, "--out", str(out), "--section", "s1"], capsys)
    assert code == 0
    pack = _pack(out)
    text = "".join(pack.values())
    assert EMAIL not in text and "jane.sample" not in text
    line = next(ln for ln in pack["index.md"].splitlines() if ln.startswith("- Section:"))
    assert "<EMAIL_1>" in line
    assert "- Redacted copy:" in pack["index.md"]
    assert "<EMAIL_1>" in pack["parts/001.md"]
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert EMAIL not in json.dumps(manifest) and "<EMAIL_1>" in manifest["section"]["title"]
    assert doc["section"] == "s1"
