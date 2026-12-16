import json
import re
from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi.contracts import Block, CliError, PageRecord, Section, est_tokens
from analyze_document_axi.pack.build import (
    DEFAULT_PART_TOKENS,
    MAX_PART_TOKENS,
    MIN_PART_TOKENS,
    build_pack,
)
from analyze_document_axi.store import Job
from helpers import (
    make_block,
    make_caption_block,
    make_figure_block,
    make_footnote_block,
    make_job,
    make_reference_block,
    make_table_block,
    with_notes,
)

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


# --- one section (X1 to X5) ----------------------------------------------------------------------


def _node(
    n: int, level: int, parent: int | None, start: int, end: int, page: int, title: str
) -> Section:
    section = _section(n, level, start, end, page, title)
    section["parent"] = None if parent is None else f"s{parent}"
    return section


def _tree_job(home: Path) -> Job:
    """Chapter One (s1) holds Method (s2) with Setup (s3) and Results (s4); Chapter Two is s5.

    Results, Chapter Two and the last page of Setup share page 3. Page 1 has the label `i`.
    """
    blocks = [
        make_block(1, 0, "Chapter One", kind="heading"),
        make_block(1, 1, "Intro text."),
        make_block(2, 0, "Method", kind="heading"),
        make_block(2, 1, "Method text."),
        make_block(2, 2, "Setup", kind="heading"),
        make_block(3, 0, "Setup text."),
        make_block(3, 1, "Results  of   the | test", kind="heading"),
        make_block(3, 2, "Results text."),
        make_block(3, 3, "7", furniture="footer"),
        make_block(3, 4, "Chapter Two", kind="heading"),
        make_block(3, 5, "Two text."),
        make_block(4, 0, "More two text."),
    ]
    sections = [
        _node(1, 1, None, 0, 9, 1, "Chapter One"),
        _node(2, 2, 1, 2, 6, 2, "Method"),
        _node(3, 3, 2, 4, 6, 2, "Setup"),
        _node(4, 2, 1, 6, 9, 3, "Results  of   the | test"),
        _node(5, 1, None, 9, 12, 3, "Chapter Two"),
    ]
    return make_job(home, pages=_pages(4, {1: "i"}), blocks=blocks, sections=sections)


def _chunks(text: str) -> list[str]:
    """The citation-led items of a part text."""
    kept = [
        "\n".join(ln for ln in c.split("\n") if not ln.startswith("<!--"))
        for c in text.split("\n\n")
    ]
    return [c.rstrip("\n") for c in kept if c.startswith("[p")]


def _all_parts(files: dict[str, str]) -> str:
    return "\n".join(t for n, t in sorted(files.items()) if n.startswith("parts/"))


def test_level_one_section_is_its_span_with_subsections(home: Path) -> None:
    files, fields = build_pack(_tree_job(home), max_part_tokens=DEFAULT_PART_TOKENS, section="s1")
    text = files["parts/001.md"]
    headings = [line for line in text.splitlines() if line.startswith("#") and "Part" not in line]
    assert headings == [
        "## s1 Chapter One",
        "### s2 Method",
        "#### s3 Setup",
        "### s4 Results of the | test",
    ]
    assert [c.split("\n")[1] for c in _chunks(text)] == [
        "Chapter One",
        "Intro text.",
        "Method",
        "Method text.",
        "Setup",
        "Setup text.",
        "Results  of   the | test",
        "Results text.",
    ]
    assert fields["counts"]["blocks"] == 8
    assert fields["counts"]["hidden_furniture"] == 1
    assert fields["counts"]["citations"] == 8
    assert fields["parts"][0]["sections"] == ["s1", "s2", "s3", "s4"]
    assert len(_table_rows(files["index.md"], "Sections")) == 4
    assert "- Sections: 4 (none)" in files["index.md"]
    assert "- Left out: 1 running header and footer blocks" in files["index.md"]


def test_level_two_section_names_its_parent(home: Path) -> None:
    files, fields = build_pack(_tree_job(home), max_part_tokens=DEFAULT_PART_TOKENS, section="s2")
    index = files["index.md"]
    assert index.startswith("# Source pack: book.pdf, section s2\n")
    assert (
        "- Section: s2 Method (level 2, pages 2-3, in Chapter One); this pack holds this "
        "section and its subsections only, not the whole document.\n"
    ) in index
    assert files["parts/001.md"].startswith("# Part 1: book.pdf, section s2\n")
    assert "### s2 Method" in files["parts/001.md"]
    assert "#### s3 Setup" in files["parts/001.md"]
    assert fields["section"] == {"id": "s2", "title": "Method", "level": 2, "pages": [2, 3]}


def test_level_one_section_line_has_no_path(home: Path) -> None:
    files, _ = build_pack(_tree_job(home), max_part_tokens=DEFAULT_PART_TOKENS, section="s5")
    assert "- Section: s5 Chapter Two (level 1, pages 3-4); this pack holds" in files["index.md"]
    assert ", in " not in files["index.md"].split("- Section:")[1].split("\n")[0]


def test_deep_section_path_and_title_with_white_space(home: Path) -> None:
    files, _ = build_pack(_tree_job(home), max_part_tokens=DEFAULT_PART_TOKENS, section="s4")
    line = next(ln for ln in files["index.md"].splitlines() if ln.startswith("- Section:"))
    assert line.startswith("- Section: s4 Results of the | test (level 2, pages 3, in Chapter One)")
    deep, _ = build_pack(_tree_job(home), max_part_tokens=DEFAULT_PART_TOKENS, section="s3")
    line = next(ln for ln in deep["index.md"].splitlines() if ln.startswith("- Section:"))
    assert "(level 3, pages 2-3, in Chapter One > Method)" in line


def test_neighbour_on_a_shared_page_is_not_in_the_pack(home: Path) -> None:
    job = _tree_job(home)
    one, _ = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS, section="s4")
    assert "Chapter Two" not in _all_parts(one) and "Two text." not in _all_parts(one)
    assert "Setup text." not in _all_parts(one)
    two, _ = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS, section="s5")
    first = _chunks(two["parts/001.md"])[0]
    assert first.split("\n")[1] == "Chapter Two"
    assert "Results text." not in _all_parts(two)


def test_page_label_line_precedes_the_first_block(home: Path) -> None:
    blocks = [
        make_block(1, 0, "Front", kind="heading"),
        make_block(2, 0, "Chapter", kind="heading"),
        make_block(2, 1, "Body."),
    ]
    sections = [_section(1, 1, 0, 1, 1), _section(2, 1, 1, 3, 2)]
    job = make_job(home, pages=_pages(2, {2: "xii"}), blocks=blocks, sections=sections)
    files, _ = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS, section="s2")
    assert "## s2 Section 2\n\n<!-- p2 = printed page xii -->\n[p2 " in files["parts/001.md"]
    assert "printed page" not in _chunks(files["parts/001.md"])[0]


def test_uncut_blocks_equal_those_of_the_whole_pack(home: Path) -> None:
    job = _book(home)
    whole, _ = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS)
    section, _ = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS, section="s1")
    mine, everything = _chunks(section["parts/001.md"]), _chunks(whole["parts/001.md"])
    assert len(mine) == 7  # Chapter One, paragraphs, code, table, Details and its text
    assert set(mine) <= set(everything)
    assert any(c.split("\n")[0].endswith("whitespace rebuilt, verify before quoting") for c in mine)
    assert any("table 2x3, 1 header row" in c.split("\n")[0] for c in mine)


def test_links_out_are_counted_and_cited_as_in_the_whole_pack(home: Path) -> None:
    box = (72, 200, 360, 300)

    def at(page: int, order: int, bbox: tuple[float, ...] = (72, 100, 360, 112)) -> str:
        return make_block(page, order, "", bbox=bbox)["id"]

    footnote = make_footnote_block(2, 1, "1 A note.", markers=["1"])
    kept_note = make_footnote_block(1, 2, "2 Kept.", markers=["2"])
    text = with_notes(make_block(1, 1, "Text 1 and 2."), ("1", footnote), ("2", kept_note))
    inner_figure = make_figure_block(
        1, 3, bbox=box, name="Figure 1", caption=at(1, 4), caption_page=1
    )
    inner_caption = make_caption_block(
        1, 4, "Figure 1. In.", name="Figure 1", number="1", target=inner_figure["id"], target_page=1
    )
    out_figure = make_figure_block(
        1, 5, bbox=box, name="Figure 2", caption=at(2, 2), caption_page=2
    )
    out_caption = make_caption_block(
        1, 6, "Figure 3. Out.", name="Figure 3", number="3", target=at(2, 3, box), target_page=2
    )
    far_caption = make_caption_block(
        2, 2, "Figure 2. Far.", name="Figure 2", number="2", target=out_figure["id"], target_page=1
    )
    far_figure = make_figure_block(
        2, 3, bbox=box, name="Figure 3", caption=out_caption["id"], caption_page=1
    )
    blocks = [
        make_block(1, 0, "One", kind="heading"),
        text,
        kept_note,
        inner_figure,
        inner_caption,
        out_figure,
        out_caption,
        make_block(2, 0, "Two", kind="heading"),
        footnote,
        far_caption,
        far_figure,
    ]
    sections = [_section(1, 1, 0, 7, 1), _section(2, 1, 7, 11, 2)]
    job = make_job(home, pages=_pages(2), blocks=blocks, sections=sections)
    whole, _ = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS)
    one, fields = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS, section="s1")
    assert "- Links out of this section: 3; a note, figure or caption citation" in one["index.md"]
    assert "is read with the page command." in one["index.md"]
    assert f"note 1 [p2 {footnote['id']}]" in one["parts/001.md"]
    assert f"note 2 [p1 {kept_note['id']}]" in one["parts/001.md"]
    assert "A note." not in one["parts/001.md"]
    assert fields["counts"]["blocks"] == 7
    assert _chunks(one["parts/001.md"]) == _chunks(whole["parts/001.md"])[:7]
    two, _ = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS, section="s2")
    assert "- Links out of this section: 2;" in two["index.md"]  # the caption and the figure
    clean, _ = build_pack(_tree_job(home), max_part_tokens=DEFAULT_PART_TOKENS, section="s1")
    assert "- Links out of this section: 0;" in clean["index.md"]


def test_reference_list_of_another_section_adds_no_block(home: Path) -> None:
    entry = make_reference_block(2, 1, "[12] Someone. A paper. 2020.", entry=12)
    blocks = [
        make_block(1, 0, "Body", kind="heading"),
        make_block(1, 1, "As shown in [12]."),
        make_block(2, 0, "References", kind="heading"),
        entry,
    ]
    sections = [_section(1, 1, 0, 2, 1), _section(2, 1, 2, 4, 2)]
    job = make_job(home, pages=_pages(2), blocks=blocks, sections=sections)
    files, fields = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS, section="s1")
    assert "Someone" not in _all_parts(files)
    assert fields["counts"]["blocks"] == 2
    assert f"analyze-document-axi reference {JOB} <citation>" in files["index.md"]
    assert "- Footnotes: 0, reference entries: 0" in files["index.md"]


def test_empty_section_gives_no_part(home: Path) -> None:
    blocks = [
        make_block(1, 0, "Body", kind="heading"),
        make_block(1, 1, "Header", furniture="header"),
        make_block(2, 0, "Next", kind="heading"),
    ]
    sections = [_section(1, 1, 0, 1, 1), _section(2, 1, 1, 3, 1, "Only furniture")]
    sections[1]["end"] = 2
    job = make_job(home, pages=_pages(2), blocks=blocks, sections=sections)
    files, fields = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS, section="s2")
    assert list(files) == ["index.md"]
    assert fields["parts"] == [] and fields["counts"]["parts"] == 0
    assert fields["section"]["pages"] == [1, 1]
    assert "- Parts: 0" in files["index.md"]
    assert "- Left out: 1 running header and footer blocks" in files["index.md"]


def test_unknown_id_and_job_without_sections_raise_the_frozen_error(home: Path) -> None:
    with pytest.raises(CliError) as err:
        build_pack(_tree_job(home), max_part_tokens=DEFAULT_PART_TOKENS, section="s999")
    assert err.value.message == f"no section s999 in job {JOB} (5 sections)"
    assert err.value.help == [f"Run `analyze-document-axi toc {JOB}` to list the section ids"]
    assert err.value.code == 1
    plain = make_job(home, pages=_pages(1), blocks=[make_block(1, 0, "x")], job_id="b" * 16)
    with pytest.raises(CliError) as err2:
        build_pack(plain, max_part_tokens=DEFAULT_PART_TOKENS, section="s1")
    assert err2.value.message == f"no section s1 in job {'b' * 16} (no sections)"


def test_section_id_is_matched_without_case_or_white_space(home: Path) -> None:
    job = _tree_job(home)
    lower = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS, section="s2")
    assert build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS, section=" S2 ") == lower


def test_section_pack_is_deterministic_and_holds_no_path(home: Path, tmp_path: Path) -> None:
    job = _tree_job(home)
    first = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS, section="s1")
    assert first == build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS, section="s1")
    for text in [*first[0].values(), json.dumps(first[1])]:
        assert ABSOLUTE.search(text) is None and str(tmp_path) not in text


def test_long_section_is_cut_into_parts_with_the_section_in_each_header(home: Path) -> None:
    blocks = [make_block(1, 0, "Big", kind="heading")]
    blocks += [make_block(n // 4 + 1, n % 4 + 1, "word " * 500) for n in range(30)]
    blocks += [make_block(9, 0, "Next", kind="heading")]
    sections = [_section(1, 1, 0, 31, 1), _section(2, 1, 31, 32, 9)]
    job = make_job(home, pages=_pages(9), blocks=blocks, sections=sections)
    files, fields = build_pack(job, max_part_tokens=MIN_PART_TOKENS, section="s1")
    parts = [t for n, t in files.items() if n.startswith("parts/")]
    assert len(parts) == fields["counts"]["parts"] > 2
    assert all(t.splitlines()[0].endswith(", section s1") for t in parts)
    assert sum(p["blocks"] for p in fields["parts"]) == 31


def test_whole_pack_has_no_section_key_and_is_the_same_with_none(home: Path) -> None:
    job = _tree_job(home)
    plain = build_pack(job, max_part_tokens=4000)
    assert build_pack(job, max_part_tokens=4000, section=None) == plain
    files, fields = plain
    assert "section" not in fields
    assert "- Section:" not in files["index.md"] and "Links out" not in files["index.md"]
    assert files["index.md"].startswith("# Source pack: book.pdf\n")
