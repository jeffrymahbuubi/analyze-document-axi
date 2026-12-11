import json
import re
from pathlib import Path
from typing import Any

from analyze_document_axi.contracts import Block, PageRecord, Section, est_tokens
from analyze_document_axi.pack.build import (
    DEFAULT_PART_TOKENS,
    MAX_PART_TOKENS,
    MIN_PART_TOKENS,
    build_pack,
)
from analyze_document_axi.store import Job
from helpers import make_block, make_job, make_table_block

JOB = "0123456789abcdef"
ABSOLUTE = re.compile(r"[A-Za-z]:[\\/]|(?:^|[\s`(\"'])/(?:Users|home|tmp|var|private)/")


def _pages(count: int, labels: dict[int, str] | None = None) -> list[PageRecord]:
    labels = labels or {}
    return [
        {
            "page": n,
            "label": labels.get(n),
            "width": 432,
            "height": 648,
            "rotation": 0,
            "blocks": 1,
        }
        for n in range(1, count + 1)
    ]


def _section(
    n: int, level: int, start: int, end: int, page: int, title: str | None = None
) -> Section:
    return {
        "id": f"s{n}",
        "level": level,
        "title": title or f"Section {n}",
        "parent": None,
        "page": page,
        "label": None,
        "source": "bookmark",
        "anchor": "matched",
        "start": start,
        "end": end,
    }


def _book_blocks() -> list[Block]:
    code = make_block(2, 1, "def run():\n    return 1", kind="code", mono=True)
    code["whitespace"] = "geometry"
    table = make_table_block(
        2,
        2,
        [["Tanggal", "Keterangan", "Saldo"], ["01/12/2026", "Setoran", "5.000.000,00"]],
        header_rows=1,
    )
    return [
        make_block(1, 0, "Chapter One", kind="heading"),
        make_block(1, 1, "First paragraph."),
        make_block(1, 2, "Running head", furniture="header"),
        make_block(2, 0, "Second paragraph."),
        code,
        table,
        make_block(3, 0, "Details", kind="heading"),
        make_block(3, 1, "Detail text."),
        make_block(4, 0, "Chapter Two", kind="heading"),
        make_block(4, 1, "Closing text."),
        make_block(4, 2, "7", furniture="footer"),
    ]


def _book(home: Path, *, file: str = "book.pdf") -> Job:
    return make_job(
        home,
        pages=_pages(4, {1: "i", 2: "ii"}),
        blocks=_book_blocks(),
        sections=[
            _section(1, 1, 0, 8, 1, "Chapter One"),
            _section(2, 2, 6, 8, 3, "Details | more"),
            _section(3, 1, 8, 11, 4, "Chapter Two"),
        ],
        toc_source="bookmarks",
        file=file,
    )


def _table_rows(text: str, heading: str) -> list[list[str]]:
    """The cells of the data rows of the table under `## heading`."""
    block = text.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in block.splitlines() if line.startswith("|")][2:]
    return [[c.strip() for c in re.split(r"(?<!\\)\|", line)[1:-1]] for line in lines]


def _level(i: int, levels: int) -> int:
    """Level 1 for one section in 50, the rest spread over levels 2 to `levels`."""
    return 1 if i % 50 == 0 else 2 + i % (levels - 1)


def _many_sections(home: Path, count: int, levels: int) -> Job:
    blocks = [make_block(i // 50 + 1, i % 50, f"Heading {i}", kind="heading") for i in range(count)]
    sections = [
        _section(i + 1, _level(i, levels), i, i + 1, i // 50 + 1, f"Section number {i + 1} title")
        for i in range(count)
    ]
    return make_job(
        home,
        pages=_pages(count // 50 + 1),
        blocks=blocks,
        sections=sections,
        toc_source="bookmarks",
    )


# --- index.md ------------------------------------------------------------------------------------


def test_index_holds_counts_and_citation_help(home: Path) -> None:
    files, _ = build_pack(_book(home), max_part_tokens=DEFAULT_PART_TOKENS)
    index = files["index.md"]
    assert index.startswith("# Source pack: book.pdf\n")
    assert f"- Job: {JOB}" in index
    assert "- Pages: 4" in index
    assert "- Sections: 3 (bookmarks)" in index
    assert "- Tables: 1" in index
    assert "- Parts: 1" in index
    assert "- Left out: 2 running header and footer blocks" in index
    assert "[p<page> <block id>]" in index
    assert "[p<page> <block id> r<row>c<col>]" in index
    assert f"analyze-document-axi page {JOB} --page <page>" in index
    assert f"analyze-document-axi table {JOB} <block id>" in index
    assert f"analyze-document-axi search {JOB} <term>" in index
    assert "names and personal details of private people" in index
    assert "whitespace rebuilt" in index
    assert index.endswith("\n")


def test_index_part_table(home: Path) -> None:
    files, _ = build_pack(_book(home), max_part_tokens=DEFAULT_PART_TOKENS)
    rows = _table_rows(files["index.md"], "Parts")
    assert rows == [["parts/001.md", "1-4", "s1-s3", str(est_tokens(files["parts/001.md"]))]]


def test_index_section_table_gives_title_pages_and_part(home: Path) -> None:
    files, _ = build_pack(_book(home), max_part_tokens=DEFAULT_PART_TOKENS)
    rows = _table_rows(files["index.md"], "Sections")
    assert rows == [
        ["s1", "1", "Chapter One", "1-3", "parts/001.md"],
        ["s2", "2", r"Details \| more", "3", "parts/001.md"],
        ["s3", "1", "Chapter Two", "4", "parts/001.md"],
    ]


def test_index_names_the_part_that_holds_each_section(home: Path) -> None:
    blocks = [make_block(n, 0, "word " * 700, kind="text") for n in range(1, 7)]
    blocks[0]["kind"] = blocks[3]["kind"] = "heading"
    sections = [_section(1, 1, 0, 3, 1), _section(2, 1, 3, 6, 4)]
    job = make_job(home, pages=_pages(6), blocks=blocks, sections=sections)
    files, fields = build_pack(job, max_part_tokens=MIN_PART_TOKENS)
    parts = [p["file"] for p in fields["parts"]]
    assert len(parts) > 1
    rows = {r[0]: r for r in _table_rows(files["index.md"], "Sections")}
    for sid in ("s1", "s2"):
        holder = [p["file"] for p in fields["parts"] if sid in p["sections"]]
        assert rows[sid][4] == holder[0]


def test_section_without_a_heading_line_has_no_part(home: Path) -> None:
    blocks = [make_block(1, 0, "Only text"), make_block(1, 1, "hdr", furniture="header")]
    job = make_job(home, pages=_pages(1), blocks=blocks, sections=[_section(1, 1, 1, 2, 1)])
    files, _ = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS)
    assert _table_rows(files["index.md"], "Sections") == [["s1", "1", "Section 1", "1", "-"]]


def test_document_without_sections(home: Path) -> None:
    job = make_job(home, pages=_pages(1), blocks=[make_block(1, 0, "Plain text.")])
    files, fields = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS)
    assert "- Sections: 0 (none)" in files["index.md"]
    assert fields["parts"][0]["sections"] == []
    assert "###" not in files["parts/001.md"]


def test_usual_book_lists_every_section(home: Path) -> None:
    job = _many_sections(home, 240, 3)
    files, _ = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS)
    rows = _table_rows(files["index.md"], "Sections")
    assert len(rows) == 240
    assert "left out" not in files["index.md"].split("## Sections")[1]


def test_long_section_list_drops_the_deepest_levels(home: Path) -> None:
    job = _many_sections(home, 3000, 4)
    files, _ = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS)
    index = files["index.md"]
    assert est_tokens(index) <= DEFAULT_PART_TOKENS
    rows = _table_rows(index, "Sections")
    found = re.search(
        r"Sections below level (\d) are left out \((\d+)\); run `(.+)` for all\.", index
    )
    assert found is not None
    depth, left_out = int(found.group(1)), int(found.group(2))
    assert 1 <= depth < 4
    assert found.group(3) == f"analyze-document-axi toc {JOB}"
    assert max(int(r[1]) for r in rows) == depth
    assert len(rows) + left_out == 3000
    assert len(rows) == sum(1 for i in range(3000) if _level(i, 4) <= depth)


def test_level_one_is_always_listed_even_over_the_cap(home: Path) -> None:
    titles = ["very long section title " * 8 + str(i) for i in range(400)]
    blocks = [make_block(i // 50 + 1, i % 50, f"H {i}", kind="heading") for i in range(400)]
    sections = [_section(i + 1, 1, i, i + 1, i // 50 + 1, titles[i]) for i in range(400)]
    sections += [_section(401, 2, 399, 400, 8, "A subsection")]
    job = make_job(home, pages=_pages(8), blocks=blocks, sections=sections)
    files, _ = build_pack(job, max_part_tokens=MIN_PART_TOKENS)
    index = files["index.md"]
    assert est_tokens(index) > MIN_PART_TOKENS
    rows = _table_rows(index, "Sections")
    assert len(rows) == 400
    assert all(r[1] == "1" for r in rows)
    assert "Sections below level 1 are left out (1)" in index


# --- parts and manifest fields -------------------------------------------------------------------


def test_part_files_hold_the_planned_parts(home: Path) -> None:
    files, fields = build_pack(_book(home), max_part_tokens=DEFAULT_PART_TOKENS)
    assert sorted(files) == ["index.md", "parts/001.md"]
    text = files["parts/001.md"]
    assert text.startswith("# Part 1: book.pdf\n")
    assert "## s1 Chapter One" in text and "### s2 Details | more" in text
    assert "<!-- p1 = printed page i -->" in text
    assert "Running head" not in text
    assert fields["parts"][0]["sections"] == ["s1", "s2", "s3"]


def test_manifest_fields_and_counts(home: Path) -> None:
    files, fields = build_pack(_book(home), max_part_tokens=4000)
    assert list(fields) == [
        "tool_version",
        "extract_schema",
        "source",
        "max_part_tokens",
        "counts",
        "parts",
    ]
    assert fields["source"] == {"name": "book.pdf", "sha256": (JOB * 4)[:64], "pages": 4}
    assert fields["max_part_tokens"] == 4000
    counts = fields["counts"]
    assert list(counts) == [
        "parts",
        "blocks",
        "tables",
        "citations",
        "hidden_furniture",
        "tokens",
        "largest_part",
    ]
    assert counts["parts"] == len(fields["parts"]) == 1
    assert counts["blocks"] == 9
    assert counts["tables"] == 1
    assert counts["citations"] == files["parts/001.md"].count("\n[p")
    assert counts["hidden_furniture"] == 2
    assert counts["tokens"] == sum(est_tokens(t) for t in files.values())
    assert counts["largest_part"] == est_tokens(files["parts/001.md"])
    entry = fields["parts"][0]
    assert list(entry) == ["file", "pages", "sections", "blocks", "tokens"]
    assert entry["file"] == "parts/001.md"
    assert entry["pages"] == [1, 4]
    assert entry["blocks"] == 9
    assert entry["tokens"] == est_tokens(files["parts/001.md"])


def test_counts_equal_the_parts_of_a_longer_pack(home: Path) -> None:
    blocks = [make_block(n // 4 + 1, n % 4, "word " * 500) for n in range(40)]
    job = make_job(home, pages=_pages(10), blocks=blocks)
    files, fields = build_pack(job, max_part_tokens=MIN_PART_TOKENS)
    counts = fields["counts"]
    parts: list[dict[str, Any]] = fields["parts"]
    assert counts["parts"] == len(parts) > 3
    assert sum(p["blocks"] for p in parts) == counts["blocks"] == 40
    assert sum(p["tokens"] for p in parts) + est_tokens(files["index.md"]) == counts["tokens"]
    assert counts["largest_part"] == max(p["tokens"] for p in parts)
    assert counts["largest_part"] <= MIN_PART_TOKENS
    assert counts["citations"] == sum(f.count("\n[p") for n, f in files.items() if n != "index.md")
    assert [p["file"] for p in parts] == [f"parts/{n:03d}.md" for n in range(1, len(parts) + 1)]


def test_part_file_names_widen_past_999_parts(home: Path) -> None:
    blocks = [make_block(i // 50 + 1, i % 50, "x" * 7500) for i in range(1001)]
    job = make_job(home, pages=_pages(21), blocks=blocks)
    files, fields = build_pack(job, max_part_tokens=MIN_PART_TOKENS)
    assert fields["counts"]["parts"] == 1001
    assert "parts/0001.md" in files and "parts/1001.md" in files
    assert "parts/001.md" not in files


def test_document_without_body_blocks(home: Path) -> None:
    blocks = [make_block(1, 0, "Head", furniture="header")]
    job = make_job(home, pages=_pages(1), blocks=blocks)
    files, fields = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS)
    assert list(files) == ["index.md"]
    assert fields["parts"] == []
    assert fields["counts"]["parts"] == 0
    assert fields["counts"]["largest_part"] == 0
    assert fields["counts"]["hidden_furniture"] == 1
    assert "- Parts: 0" in files["index.md"]


def test_cap_constants() -> None:
    assert (MIN_PART_TOKENS, DEFAULT_PART_TOKENS, MAX_PART_TOKENS) == (2000, 8000, 20000)


# --- no local paths, no dates, same bytes --------------------------------------------------------


def test_no_file_holds_an_absolute_path_or_a_date(home: Path, tmp_path: Path) -> None:
    files, fields = build_pack(_book(home), max_part_tokens=DEFAULT_PART_TOKENS)
    texts = [*files.values(), json.dumps(fields)]
    for text in texts:
        assert str(tmp_path) not in text
        assert str(home) not in text
        assert home.name not in text.replace("home", "")  # pytest tmp folder name is unique
        assert ABSOLUTE.search(text) is None
        assert "2026-01-01" not in text  # the job's created_at
        assert "created_at" not in text


def test_same_job_twice_gives_equal_output(home: Path) -> None:
    job = _book(home)
    assert build_pack(job, max_part_tokens=4000) == build_pack(job, max_part_tokens=4000)


def test_same_document_in_another_store_gives_equal_output(home: Path, tmp_path: Path) -> None:
    other = tmp_path / "elsewhere" / "deeper"
    other.mkdir(parents=True)
    first = build_pack(_book(home), max_part_tokens=DEFAULT_PART_TOKENS)
    second = build_pack(_book(other), max_part_tokens=DEFAULT_PART_TOKENS)
    assert first == second


def test_another_cap_gives_another_pack(home: Path) -> None:
    blocks = [make_block(n // 4 + 1, n % 4, "word " * 500) for n in range(40)]
    job = make_job(home, pages=_pages(10), blocks=blocks)
    small = build_pack(job, max_part_tokens=2000)[1]["counts"]["parts"]
    large = build_pack(job, max_part_tokens=8000)[1]["counts"]["parts"]
    assert small > large
