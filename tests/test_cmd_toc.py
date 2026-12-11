from pathlib import Path

import pytest

from analyze_document_axi import cli
from analyze_document_axi.contracts import PageRecord, Section, TocSource, est_tokens
from helpers import make_block, make_job, run_cli

JOB = "0123456789abcdef"


def _pages(count: int) -> list[PageRecord]:
    return [
        {
            "page": n,
            "label": None if n < 3 else str(n - 2),
            "width": 432,
            "height": 648,
            "rotation": 0,
            "blocks": 1,
        }
        for n in range(1, count + 1)
    ]


def _section(
    n: int, level: int = 1, parent: str | None = None, title: str | None = None
) -> Section:
    return {
        "id": f"s{n}",
        "level": level,
        "title": title or f"Section number {n} with a reasonably long descriptive title",
        "parent": parent,
        "page": n,
        "label": None if n < 3 else str(n - 2),
        "source": "bookmark",
        "anchor": "matched" if n % 2 else "page",
        "start": n - 1,
        "end": n + 1,
    }


def _job(home: Path, sections: list[Section], toc_source: TocSource = "bookmarks") -> None:
    count = max([s["page"] for s in sections], default=1)
    make_job(
        home,
        pages=_pages(count),
        blocks=[make_block(n, 0, f"text {n}") for n in range(1, count + 1)],
        sections=sections,
        toc_source=toc_source,
    )


def test_bookmarked_book_lists_rows_with_count(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, [_section(n) for n in range(1, 97)])
    code, doc = run_cli(["toc", JOB, "--limit", "96", "--max-tokens", "20000"], capsys)
    assert code == 0
    assert doc["toc_source"] == "bookmarks"
    assert doc["job"] == JOB
    assert doc["file"] == "book.pdf"
    assert doc["source"] == str((home / "jobs" / JOB / "sections.json").absolute())
    assert Path(doc["source"]).is_file()
    assert doc["count"] == "96 of 96 total"
    assert list(doc["sections"][0]) == ["id", "level", "title", "page", "label"]
    assert doc["sections"][0] == {
        "id": "s1",
        "level": 1,
        "title": "Section number 1 with a reasonably long descriptive title",
        "page": 1,
        "label": None,
    }
    assert doc["sections"][2]["label"] == "1"
    assert list(doc)[:6] == ["job", "file", "toc_source", "source", "count", "sections"]
    assert any(f"section {JOB} s1" in line for line in doc["help"])
    assert any(f"page {JOB} --page 1" in line for line in doc["help"])


def test_heuristic_tree_is_named(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    heading = _section(1)
    heading["source"], heading["anchor"] = "heuristic", "heading"
    _job(home, [heading], toc_source="heuristic")
    code, doc = run_cli(["toc", JOB], capsys)
    assert code == 0
    assert doc["toc_source"] == "heuristic"


def test_bookmarks_with_heading_subsections_show_the_source_and_anchors(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    chapter = _section(1, 1)
    chapter["anchor"] = "matched"
    added = [_section(2, 2, "s1"), _section(3, 3, "s2")]
    for row in added:
        row["source"], row["anchor"] = "heuristic", "heading"
    last = _section(4, 1)
    last["anchor"] = "page"
    _job(home, [chapter, *added, last], toc_source="bookmarks+headings")
    code, doc = run_cli(["toc", JOB, "--fields", "anchor"], capsys)
    assert code == 0
    assert doc["toc_source"] == "bookmarks+headings"
    assert doc["count"] == "4 of 4 total"
    assert [(row["id"], row["anchor"]) for row in doc["sections"]] == [
        ("s1", "matched"),
        ("s2", "heading"),
        ("s3", "heading"),
        ("s4", "page"),
    ]
    _, plain = run_cli(["toc", JOB], capsys)
    assert plain["toc_source"] == "bookmarks+headings"
    assert "anchor" not in plain["sections"][0]


def test_depth_keeps_chapters_only(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sections = [
        _section(1, 1),
        _section(2, 2, "s1"),
        _section(3, 3, "s2"),
        _section(4, 1),
        _section(5, 2, "s4"),
    ]
    _job(home, sections)
    code, doc = run_cli(["toc", JOB, "--depth", "1"], capsys)
    assert code == 0
    assert [row["id"] for row in doc["sections"]] == ["s1", "s4"]
    assert doc["count"] == "2 of 2 total"
    _, deeper = run_cli(["toc", JOB, "--depth", "2"], capsys)
    assert [row["id"] for row in deeper["sections"]] == ["s1", "s2", "s4", "s5"]
    _, everything = run_cli(["toc", JOB], capsys)
    assert any("--depth 1" in line for line in everything["help"])
    assert not any("--depth 1" in line for line in doc["help"])


def test_no_sections_is_a_definitive_empty_state(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, [], toc_source="none")
    code, doc = run_cli(["toc", JOB], capsys)
    assert code == 0
    assert doc["toc_source"] == "none"
    assert doc["message"].startswith("0 sections found")
    assert "sections" not in doc
    assert "count" not in doc
    assert doc["help"] == [f"Run `analyze-document-axi page {JOB} --page 1` to read the first page"]


def test_extra_fields_parent_anchor_blocks(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, [_section(1, 1), _section(2, 2, "s1"), _section(3, 2, "s1")])
    code, doc = run_cli(["toc", JOB, "--fields", "blocks,parent,anchor"], capsys)
    assert code == 0
    assert list(doc["sections"][1]) == [
        "id",
        "level",
        "title",
        "page",
        "label",
        "parent",
        "anchor",
        "blocks",
    ]
    assert doc["sections"][1]["parent"] == "s1"
    assert doc["sections"][0]["parent"] is None
    assert doc["sections"][1]["anchor"] == "page"
    assert doc["sections"][1]["blocks"] == 2
    _, only = run_cli(["toc", JOB, "--fields", "blocks"], capsys)
    assert list(only["sections"][0])[-2:] == ["label", "blocks"]


def test_unknown_field_is_a_usage_error_listing_valid_names(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, [_section(1)])
    code, doc = run_cli(["toc", JOB, "--fields", "parent,colour"], capsys)
    assert code == 2
    assert "colour" in doc["error"]
    for name in ("parent", "anchor", "blocks"):
        assert name in doc["error"]


def test_rows_are_dropped_to_fit_and_offset_continues(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, [_section(n) for n in range(1, 401)])
    base = ["toc", JOB, "--max-tokens", "1500"]
    code, doc = run_cli(base, capsys)
    assert code == 0
    shown = len(doc["sections"])
    assert 0 < shown < 200  # the default limit is 200 rows; the budget cuts earlier
    assert doc["count"] == f"{shown} of 400 total"
    assert doc["help"][0] == (
        f"Run `analyze-document-axi toc {JOB} --max-tokens 1500 --offset {shown}` "
        f"for the next {400 - shown} sections"
    )
    # following --offset lists every section once
    seen = [row["id"] for row in doc["sections"]]
    while len(seen) < 400:
        code, doc = run_cli([*base, "--offset", str(len(seen))], capsys)
        assert code == 0
        seen += [row["id"] for row in doc["sections"]]
    assert seen == [f"s{n}" for n in range(1, 401)]


def test_output_stays_within_the_budget(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, [_section(n) for n in range(1, 401)])
    assert cli.run(["toc", JOB, "--max-tokens", "800"]) == 0
    assert est_tokens(capsys.readouterr().out) <= 800


def test_limit_pages_the_list(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, [_section(n) for n in range(1, 31)])
    _, doc = run_cli(["toc", JOB, "--limit", "5", "--offset", "10"], capsys)
    assert [row["id"] for row in doc["sections"]] == [f"s{n}" for n in range(11, 16)]
    assert doc["count"] == "5 of 30 total"
    assert doc["help"][0].startswith(f"Run `analyze-document-axi toc {JOB} --limit 5 --offset 15`")


def test_offset_past_the_end_says_so(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, [_section(n) for n in range(1, 4)])
    code, doc = run_cli(["toc", JOB, "--offset", "10"], capsys)
    assert code == 0
    assert doc["message"] == "0 sections from offset 10 (3 in total)"


def test_job_errors(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, [_section(1)])
    code, doc = run_cli(["toc", "deadbeef"], capsys)
    assert code == 1
    assert any("analyze-document-axi`" in line for line in doc["help"])
    code, doc = run_cli(["toc", "012"], capsys)
    assert code == 2
    assert run_cli(["toc", JOB, "--depth", "0"], capsys)[0] == 2
    assert run_cli(["toc", JOB, "--limit", "x"], capsys)[0] == 2


def test_help_lists_flags_and_examples(capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["toc", "--help"], capsys)
    assert code == 0
    flags = " ".join(f["flag"] for f in doc["flags"])
    for name in ("--depth", "--fields", "--limit", "--offset"):
        assert name in flags
    assert 1 <= len(doc["examples"]) <= 3
    assert all(x.startswith("analyze-document-axi toc") for x in doc["examples"])
