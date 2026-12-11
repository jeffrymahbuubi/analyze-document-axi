import os
import subprocess
import sys
from pathlib import Path

import pytest

from analyze_document_axi.contracts import Block, PageRecord, Section
from helpers import make_block, make_job, run_cli

JOB = "0123456789abcdef"
LABELS = {1: "i", 2: "ii", 3: "1", 4: "2"}


def _section(
    sid: str, title: str, level: int, parent: str | None, page: int, start: int, end: int
) -> Section:
    return {
        "id": sid,
        "level": level,
        "title": title,
        "parent": parent,
        "page": page,
        "label": LABELS.get(page),
        "source": "bookmark",
        "anchor": "matched",
        "start": start,
        "end": end,
    }


def _fixture(home: Path) -> list[Block]:
    """Blocks 0-1 intro, then s4 (blocks 2-9) with children s5 (4-5) and s6 (6-9), then s7."""
    blocks = [
        make_block(1, 0, "Front matter"),
        make_block(2, 0, "Preface text"),
        make_block(3, 0, "Chapter 2 title", kind="heading"),
        make_block(3, 1, "Opening paragraph of chapter 2"),
        make_block(3, 2, "Section 2.1 title", kind="heading"),
        make_block(3, 3, "Text of section 2.1"),
        make_block(3, 4, "Section 2.2 title", kind="heading"),
        make_block(4, 0, "def f(x):\n    if x:\n        return 1", kind="code", mono=True),
        make_block(4, 1, "More text of section 2.2"),
        make_block(4, 2, "212", furniture="footer"),
        make_block(4, 3, "Chapter 3 title", kind="heading"),
        make_block(4, 4, "Chapter 3 text"),
    ]
    blocks[7]["whitespace"] = "geometry"
    sections = [
        _section("s3", "Preface", 1, None, 2, 1, 2),
        _section("s4", "Chapter 2", 1, None, 3, 2, 10),
        _section("s5", "Section 2.1", 2, "s4", 3, 4, 6),
        _section("s6", "Section 2.2", 2, "s4", 3, 6, 10),
        _section("s7", "Chapter 3", 1, None, 4, 10, 12),
    ]
    pages: list[PageRecord] = [
        {
            "page": n,
            "label": LABELS[n],
            "width": 432,
            "height": 648,
            "rotation": 0,
            "blocks": sum(1 for b in blocks if b["page"] == n),
        }
        for n in (1, 2, 3, 4)
    ]
    make_job(home, pages=pages, blocks=blocks, sections=sections, toc_source="bookmarks")
    return blocks


def test_section_with_subsections_lists_children_and_the_subtree_blocks(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _fixture(home)
    code, doc = run_cli(["section", JOB, "s4"], capsys)
    assert code == 0
    assert list(doc)[:11] == [
        "job",
        "file",
        "section",
        "title",
        "level",
        "pages",
        "toc_source",
        "source",
        "children",
        "count",
        "truncated",
    ]
    assert doc["section"] == "s4"
    assert doc["title"] == "Chapter 2"
    assert doc["level"] == 1
    assert "path" not in doc  # a top-level section has no ancestors
    assert doc["pages"] == "3-4"
    assert doc["toc_source"] == "bookmarks"
    assert doc["source"] == str((home / "jobs" / JOB / "blocks.json").absolute())
    assert Path(doc["source"]).is_file()
    assert doc["file"] == "book.pdf"
    assert doc["children"] == [
        {"id": "s5", "title": "Section 2.1", "page": 3},
        {"id": "s6", "title": "Section 2.2", "page": 3},
    ]
    assert "children_more" not in doc
    # blocks 2-9 minus the footer, in document order
    assert [r["id"] for r in doc["blocks"]] == [
        b["id"] for b in blocks[2:10] if b["furniture"] is None
    ]
    assert doc["hidden_furniture"] == 1
    assert doc["count"] == "7 of 7 total"
    assert doc["truncated"] is False
    assert "next" not in doc


def test_rows_hold_their_own_page_and_label(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _fixture(home)
    _, doc = run_cli(["section", JOB, "s4"], capsys)
    assert list(doc["blocks"][0]) == ["id", "page", "label", "kind", "bbox", "text"]
    assert [(r["page"], r["label"]) for r in doc["blocks"]] == [(3, "1")] * 5 + [(4, "2")] * 2
    assert doc["blocks"][0]["kind"] == "heading"
    assert doc["blocks"][5]["kind"] == "code"


def test_code_rows_keep_their_spaces_and_flag_rebuilt_whitespace(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _fixture(home)
    _, doc = run_cli(["section", JOB, "s6"], capsys)
    code_row = next(r for r in doc["blocks"] if r["kind"] == "code")
    assert code_row["text"] == "def f(x):\n    if x:\n        return 1"
    assert doc["rebuilt_whitespace"] == [blocks[7]["id"]]


def test_path_names_the_ancestors_and_pages_the_range(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _fixture(home)
    _, doc = run_cli(["section", JOB, "s6"], capsys)
    assert doc["path"] == "Chapter 2"
    assert doc["pages"] == "3-4"
    assert "children" not in doc
    assert any(f"section {JOB} s4" in line for line in doc["help"])  # the parent
    _, single = run_cli(["section", JOB, "s5"], capsys)
    assert single["pages"] == "3"


def test_deep_path_joins_titles_with_a_separator(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = [make_block(1, i, f"b{i}") for i in range(3)]
    sections = [
        _section("s1", "Part", 1, None, 1, 0, 3),
        _section("s2", "Chapter", 2, "s1", 1, 1, 3),
        _section("s3", "Topic", 3, "s2", 1, 2, 3),
    ]
    pages: list[PageRecord] = [
        {"page": 1, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 3}
    ]
    make_job(home, pages=pages, blocks=blocks, sections=sections, toc_source="bookmarks")
    _, doc = run_cli(["section", JOB, "s3"], capsys)
    assert doc["path"] == "Part > Chapter"
    assert doc["blocks"][0]["label"] is None


def test_children_are_capped_at_twenty(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = [make_block(1, i, f"b{i}") for i in range(30)]
    sections = [_section("s1", "Book", 1, None, 1, 0, 30)] + [
        _section(f"s{n + 2}", f"Child {n}", 2, "s1", 1, n, n + 1) for n in range(25)
    ]
    pages: list[PageRecord] = [
        {"page": 1, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 30}
    ]
    make_job(home, pages=pages, blocks=blocks, sections=sections, toc_source="bookmarks")
    _, doc = run_cli(["section", JOB, "s1", "--max-tokens", "20000"], capsys)
    assert len(doc["children"]) == 20
    assert doc["children"][0]["id"] == "s2"
    assert doc["children_more"] == 5


def test_unknown_section_points_to_toc(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _fixture(home)
    code, doc = run_cli(["section", JOB, "s999"], capsys)
    assert code == 1
    assert "s999" in doc["error"]
    assert doc["help"] == [f"Run `analyze-document-axi toc {JOB}` to list the section ids"]


def test_furniture_flag_includes_headers_and_footers(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _fixture(home)
    _, doc = run_cli(["section", JOB, "s6", "--furniture"], capsys)
    assert [r["kind"] for r in doc["blocks"]] == ["heading", "code", "text", "footer"]
    assert "hidden_furniture" not in doc


def test_truncated_section_continues_with_a_cursor(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = [make_block(1, i, f"Paragraph {i} " + "words " * 80) for i in range(60)]
    section = _section("s4", "Long", 1, None, 1, 0, 60)
    pages: list[PageRecord] = [
        {"page": 1, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 60}
    ]
    make_job(home, pages=pages, blocks=blocks, sections=[section], toc_source="bookmarks")
    code, doc = run_cli(["section", JOB, "s4", "--max-tokens", "800"], capsys)
    assert code == 0
    shown = len(doc["blocks"])
    assert 0 < shown < 60
    assert doc["truncated"] is True
    assert doc["count"] == f"{shown} of 60 total"
    assert doc["next"] == f"c{shown}.0"
    assert doc["help"][0] == (
        f"Run `analyze-document-axi section {JOB} s4 --cursor c{shown}.0 --max-tokens 800` "
        "to continue this section"
    )
    ids = [r["id"] for r in doc["blocks"]]
    cursor = doc["next"]
    while cursor:
        _, doc = run_cli(["section", JOB, "s4", "--max-tokens", "800", "--cursor", cursor], capsys)
        ids += [r["id"] for r in doc["blocks"]]
        cursor = doc.get("next")
    assert ids == [b["id"] for b in blocks]


def test_cursor_outside_the_section_is_a_usage_error(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _fixture(home)
    code, doc = run_cli(["section", JOB, "s5", "--cursor", "c0.0"], capsys)  # block 0 is before s5
    assert code == 2
    assert "not in this view" in doc["error"]
    assert run_cli(["section", JOB, "s5", "--cursor", "c6.0"], capsys)[0] == 2  # after s5's span
    assert run_cli(["section", JOB, "s5", "--cursor", "c4.0"], capsys)[0] == 0
    assert run_cli(["section", JOB, "s5", "--cursor", "c4.1"], capsys)[0] == 2  # past its last line
    assert run_cli(["section", JOB, "s5", "--cursor", "nope"], capsys)[0] == 2


def test_section_without_blocks_is_an_empty_state(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = [make_block(1, 0, "only")]
    sections = [_section("s1", "Empty", 1, None, 1, 1, 1)]
    pages: list[PageRecord] = [
        {"page": 1, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 1}
    ]
    make_job(home, pages=pages, blocks=blocks, sections=sections, toc_source="bookmarks")
    code, doc = run_cli(["section", JOB, "s1"], capsys)
    assert code == 0
    assert doc["message"] == "section s1 holds 0 text blocks"
    assert doc["count"] == "0 of 0 total"
    assert doc["truncated"] is False
    assert "blocks" not in doc
    assert "hidden_furniture" not in doc
    assert list(doc).index("count") < list(doc).index("truncated") < list(doc).index("message")


def test_section_with_only_furniture_says_how_many_are_hidden(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = [make_block(1, 0, "ii", furniture="footer")]
    sections = [_section("s1", "Only furniture", 1, None, 1, 0, 1)]
    pages: list[PageRecord] = [
        {"page": 1, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 1}
    ]
    make_job(home, pages=pages, blocks=blocks, sections=sections, toc_source="bookmarks")
    code, doc = run_cli(["section", JOB, "s1"], capsys)
    assert code == 0
    assert doc["message"] == "section s1 holds 0 text blocks"
    assert doc["count"] == "0 of 0 total"
    assert doc["truncated"] is False
    assert doc["hidden_furniture"] == 1
    assert any("--furniture" in line for line in doc["help"])


def test_bad_arguments_are_usage_errors(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _fixture(home)
    assert run_cli(["section", JOB], capsys)[0] == 2
    assert run_cli(["section", JOB, "s4", "s5"], capsys)[0] == 2
    assert run_cli(["section", JOB, "s4", "--page", "3"], capsys)[0] == 2


def test_help_lists_flags_and_examples(capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["section", "--help"], capsys)
    assert code == 0
    flags = " ".join(f["flag"] for f in doc["flags"])
    for name in ("--cursor", "--furniture", "--max-tokens"):
        assert name in flags
    assert 1 <= len(doc["examples"]) <= 3
    assert all(x.startswith("analyze-document-axi section") for x in doc["examples"])


def test_lookups_answer_without_the_pdf_library(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _fixture(home)
    monkeypatch.setitem(sys.modules, "pymupdf", None)  # an import of pymupdf now fails
    for argv in (
        [],
        ["toc", JOB],
        ["page", JOB, "--page", "3"],
        ["page", JOB, "--label", "2"],
        ["section", JOB, "s4"],
    ):
        code, doc = run_cli(argv, capsys)
        assert code == 0, doc
        assert "error" not in doc


def test_lookups_never_import_the_pdf_library_in_a_fresh_process(home: Path) -> None:
    _fixture(home)
    script = (
        "import sys\n"
        "from analyze_document_axi import cli\n"
        "codes = [cli.run(argv) for argv in (\n"
        f"    [], ['toc', '{JOB}'], ['page', '{JOB}', '--page', '3'], ['section', '{JOB}', 's4'],\n"
        ")]\n"
        "assert codes == [0, 0, 0, 0], codes\n"
        "assert 'pymupdf' not in sys.modules\n"
    )
    env = {**os.environ, "ANALYZE_DOCUMENT_AXI_HOME": str(home)}
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
