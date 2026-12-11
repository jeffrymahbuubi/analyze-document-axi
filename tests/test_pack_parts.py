"""`pack/parts.py` (rules P1-P6 of `openspec/changes/add-search-export/design.md`) on hand-built
blocks, sections and pages with invented data. The scenarios are those of "Parts hold the whole
text in document order", "Parts break along sections", "Printed page labels in parts" and "Part
size cap" in `specs/knowledge-export/spec.md`."""

import re
from dataclasses import dataclass

from analyze_document_axi.contracts import Block, PageRecord, Section, est_tokens
from analyze_document_axi.pack.parts import Part, plan_parts
from analyze_document_axi.pack.render import CITATION
from helpers import make_block, make_table_block

JOB = "0123456789abcdef"
NAME = "book.pdf"
CAP = 8000
DATA_ROW = re.compile(r"\| r\d+ \|")


def tokens_text(tokens: int) -> str:
    """Lines of 79 characters: 20 tokens per line."""
    return "\n".join("w" * 79 for _ in range(max(1, tokens // 20)))


def pages(count: int, labels: dict[int, str] | None = None) -> list[PageRecord]:
    labels = labels or {}
    return [
        {
            "page": n,
            "label": labels.get(n),
            "width": 432.0,
            "height": 648.0,
            "rotation": 0,
            "blocks": 1,
        }
        for n in range(1, count + 1)
    ]


def section(
    sid: str, level: int, title: str, start: int, end: int, parent: str | None = None
) -> Section:
    return {
        "id": sid,
        "level": level,
        "title": title,
        "parent": parent,
        "page": 1,
        "label": None,
        "source": "bookmark",
        "anchor": "matched",
        "start": start,
        "end": end,
    }


def plan(
    blocks: list[Block],
    sections: list[Section] | None = None,
    page_records: list[PageRecord] | None = None,
    cap: int = CAP,
) -> list[Part]:
    records = page_records or pages(max((b["page"] for b in blocks), default=1))
    return plan_parts(blocks, sections or [], records, job_id=JOB, name=NAME, max_tokens=cap)


def after_header(part: Part) -> list[str]:
    lines = part.text.split("\n")
    assert lines[4] == ""  # the header is five lines
    return lines[5:]


@dataclass
class Piece:
    id: str
    note: str
    body: list[str]


def parse(parts: list[Part]) -> list[Piece]:
    """The citation lines of the parts with the lines printed under them."""
    out: list[Piece] = []
    for part in parts:
        lines = after_header(part)
        i = 0
        while i < len(lines):
            found = CITATION.match(lines[i])
            if not found:
                i += 1
                continue
            note = lines[i][found.end() :].strip()
            i += 1
            body: list[str] = []
            if lines[i].startswith("`"):
                fence = lines[i].removesuffix("text")
                i += 1
                while lines[i] != fence:
                    body.append(lines[i])
                    i += 1
                i += 1
            else:
                while i < len(lines) and lines[i] != "":
                    body.append(lines[i])
                    i += 1
            out.append(Piece(found.group(2), note, body))
    return out


def test_header_and_final_newline() -> None:
    blocks = [make_block(1, 0, "alpha"), make_block(1, 1, "beta")]
    parts = plan(blocks, cap=2000)
    assert len(parts) == 1
    text = parts[0].text
    assert text.startswith(
        "# Part 1: book.pdf\n\n"
        f"Job {JOB}. Cite a block as [p<page> <block id>] and a table cell as "
        "[p<page> <block id> r<row>c<col>].\n"
        f"Check a citation with `analyze-document-axi page {JOB} --page <page>`.\n\n"
    )
    assert text.endswith("beta\n")
    assert not text.endswith("\n\n")
    assert all(CITATION.search(line) is None for line in text.split("\n")[:5])


def test_every_body_line_once_in_order_without_furniture() -> None:
    blocks = [
        make_block(1, 0, "Running head", furniture="header"),
        make_block(1, 1, "Title of the paper", kind="heading", bold=True),
        make_block(1, 2, "first paragraph\nsecond line"),
        make_block(1, 3, "def f():\n    return 1\n\n    return 2", kind="code", mono=True),
        make_table_block(1, 4, [["A", "B"], ["1", "2"], ["3", "4"]], header_rows=1),
        make_block(1, 5, "1", furniture="footer"),
        make_block(2, 0, "last paragraph"),
    ]
    parts = plan(blocks, cap=100)
    assert len(parts) > 1
    pieces = parse(parts)
    body = [b for b in blocks if not b["furniture"]]
    assert [p.id for p in pieces] == [b["id"] for b in body]
    for piece, block in zip(pieces, body, strict=True):
        if block["kind"] != "table":
            assert "\n".join(piece.body) == block["text"]
    assert pieces[2].body[-2:] == ["", "    return 2"]
    joined = "".join(p.text for p in parts)
    assert "Running head" not in joined
    assert "\n1\n" not in joined


def test_every_table_row_once() -> None:
    rows = [["Nomor", "Nilai"], *([f"n{n}", f"{n},00"] for n in range(1, 40))]
    block = make_table_block(1, 0, rows, header_rows=1)
    pieces = parse(plan([block]))
    data = [line for line in pieces[0].body if DATA_ROW.match(line)]
    assert len(data) == 39
    assert [line.split(" | ")[0] for line in data] == [f"| r{n}" for n in range(2, 41)]


def test_section_heading_line_before_its_first_block() -> None:
    blocks = [make_block(1, 0, "intro"), make_block(1, 1, "attention text")]
    secs = [section("s41", 2, "3.2 Attention", 1, 2)]
    text = plan(blocks, secs)[0].text
    lines = text.split("\n")
    at = lines.index("### s41 3.2 Attention")
    assert lines[at + 1] == ""
    assert CITATION.match(lines[at + 2]) is not None
    assert f"[p1 {blocks[1]['id']}]" == lines[at + 2]
    assert lines.index(f"[p1 {blocks[0]['id']}]") < at


def test_heading_hashes_are_capped_and_titles_collapsed() -> None:
    blocks = [make_block(1, 0, "x")]
    secs = [section("s1", 9, "A  title\twith   spaces", 0, 1)]
    assert "###### s1 A title with spaces\n" in plan(blocks, secs)[0].text


def test_section_that_starts_on_furniture_prints_before_the_next_body_block() -> None:
    blocks = [make_block(1, 0, "head", furniture="header"), make_block(1, 1, "body")]
    secs = [section("s1", 1, "One", 0, 2)]
    parts = plan(blocks, secs)
    lines = after_header(parts[0])
    assert lines[0] == "## s1 One"
    assert parts[0].sections == ("s1",)


def test_document_without_sections() -> None:
    blocks = [make_block(1, n, f"paragraph {n}") for n in range(3)]
    parts = plan(blocks)
    assert parts[0].sections == ()
    assert not any(line.startswith("##") for line in parts[0].text.split("\n"))


def test_no_body_blocks_gives_no_part() -> None:
    assert plan([]) == []
    assert plan([make_block(1, 0, "head", furniture="header")]) == []


def test_part_fields() -> None:
    blocks = [
        make_block(3, 0, tokens_text(3000)),
        make_block(4, 1, tokens_text(3000)),
        make_block(5, 2, tokens_text(3000)),
        make_block(6, 3, tokens_text(100)),
    ]
    secs = [section("s1", 1, "One", 0, 3), section("s2", 2, "Two", 2, 4, "s1")]
    one, two = plan(blocks, secs)
    assert (one.number, two.number) == (1, 2)
    assert (one.first_page, one.last_page) == (3, 4)
    assert (two.first_page, two.last_page) == (5, 6)
    assert one.sections == ("s1",) and two.sections == ("s2",)
    assert (one.blocks, one.citations) == (2, 2)
    assert (two.blocks, two.citations) == (2, 2)
    assert two.text.startswith("# Part 2: book.pdf\n")


def test_chapters_of_a_book() -> None:
    blocks = [make_block(1, n, tokens_text(1000)) for n in range(5)]
    blocks += [make_block(2, 5 + n, tokens_text(1000)) for n in range(3)]
    secs = [section("s1", 1, "One", 0, 5), section("s2", 1, "Two", 5, 8)]
    one, two = plan(blocks, secs)
    assert one.sections == ("s1",)
    assert two.sections == ("s2",)
    assert after_header(two)[0] == "## s2 Two"


def test_level_one_section_shares_a_part_that_is_less_than_half_full() -> None:
    blocks = [make_block(1, 0, tokens_text(1000)), make_block(1, 1, tokens_text(1000))]
    secs = [section("s1", 1, "One", 0, 1), section("s2", 1, "Two", 1, 2)]
    parts = plan(blocks, secs)
    assert len(parts) == 1
    assert parts[0].sections == ("s1", "s2")


def test_short_sections_share_parts() -> None:
    blocks = [make_block(n // 2 + 1, n, tokens_text(800)) for n in range(10)]
    secs = [section(f"s{n + 1}", 1, f"Section {n + 1}", n, n + 1) for n in range(10)]
    parts = plan(blocks, secs)
    assert 1 < len(parts) < 10
    for part in parts[1:]:
        assert after_header(part)[0].startswith("## s")
    assert [s for p in parts for s in p.sections] == [f"s{n + 1}" for n in range(10)]


def test_subsection_kept_whole() -> None:
    blocks = [
        make_block(1, 0, tokens_text(6400)),  # s1 own block: 1500 tokens of room are left
        make_block(2, 1, tokens_text(1250)),  # s2, level 2: 2500 tokens of own blocks
        make_block(2, 2, tokens_text(1250)),
    ]
    secs = [section("s1", 1, "One", 0, 3), section("s2", 2, "Two", 1, 3, "s1")]
    one, two = plan(blocks, secs)
    assert one.sections == ("s1",)
    assert after_header(two)[0] == "### s2 Two"
    assert (two.blocks, two.citations) == (2, 2)


def test_section_larger_than_a_part_is_cut_inside_its_own_blocks() -> None:
    blocks = [make_block(1, 0, tokens_text(1000))]
    blocks += [make_block(1, n, tokens_text(2000)) for n in range(1, 8)]  # 14000 tokens of own
    secs = [section("s1", 2, "One", 0, 1), section("s2", 2, "Two", 1, 8)]
    parts = plan(blocks, secs)
    assert len(parts) == 3
    assert parts[0].sections == ("s1", "s2")  # (b) does not fire: s2 does not fit an empty part
    assert parts[1].sections == ()


def test_a_block_that_does_not_fit_starts_the_next_part() -> None:
    blocks = [make_block(1, n, tokens_text(3000)) for n in range(3)]
    one, two = plan(blocks)
    assert (one.blocks, two.blocks) == (2, 1)
    assert est_tokens(one.text) <= CAP


def test_page_label_line_precedes_the_first_block_of_a_page() -> None:
    blocks = [
        make_block(14, 0, "first on 14"),
        make_block(14, 1, "second on 14"),
        make_block(15, 2, "on 15"),
    ]
    text = plan(blocks, page_records=pages(15, {14: "xii", 15: "xiii"}))[0].text
    lines = text.split("\n")
    assert lines.count("<!-- p14 = printed page xii -->") == 1
    assert lines.index("<!-- p14 = printed page xii -->") + 1 == lines.index(
        f"[p14 {blocks[0]['id']}]"
    )
    assert lines.index("<!-- p15 = printed page xiii -->") + 1 == lines.index(
        f"[p15 {blocks[2]['id']}]"
    )


def test_label_line_follows_the_section_heading_line() -> None:
    blocks = [make_block(14, 0, "first")]
    secs = [section("s1", 1, "One", 0, 1)]
    lines = after_header(plan(blocks, secs, pages(14, {14: "xii"}))[0])
    assert lines[:3] == ["## s1 One", "", "<!-- p14 = printed page xii -->"]


def test_no_labels_no_label_lines() -> None:
    blocks = [make_block(1, 0, "a"), make_block(2, 1, "b")]
    assert "printed page" not in plan(blocks)[0].text


def test_pages_without_a_label_get_no_line() -> None:
    blocks = [make_block(1, 0, "a"), make_block(2, 1, "b")]
    text = plan(blocks, page_records=pages(2, {2: "2"}))[0].text
    assert "<!-- p1 =" not in text
    assert "<!-- p2 = printed page 2 -->" in text


def test_code_block_of_900_lines_is_cut_after_whole_lines() -> None:
    lines = [f"    value_{n:03d} = compute({n:03d})" for n in range(900)]
    block = make_block(1, 0, "\n".join(lines), kind="code", mono=True)
    parts = plan([make_block(1, 1, "before"), block], cap=2000)
    assert len(parts) >= 3
    assert all(est_tokens(p.text) <= 2000 for p in parts)
    pieces = [p for p in parse(parts) if p.id == block["id"]]
    assert len(pieces) >= 3
    expected_first = 1
    joined: list[str] = []
    for piece in pieces:
        assert "lines " in piece.note and piece.note.endswith(" of 900")
        span = piece.note.split("lines ")[1].split(" of ")[0]
        first, last = (int(x) for x in span.split("-"))
        assert first == expected_first
        assert len(piece.body) == last - first + 1 >= 1
        joined += piece.body
        expected_first = last + 1
    assert expected_first == 901
    assert joined == lines
    # each piece is a fenced block of its own
    assert sum(p.text.count("```text") for p in parts) == len(pieces)
    assert sum(p.blocks for p in parts) == 2
    assert sum(p.citations for p in parts) == 1 + len(pieces)


def test_table_of_400_rows_is_cut_after_whole_rows_with_its_header() -> None:
    rows = [["Nomor", "Uraian", "Nilai"]]
    rows += [[f"n{n}", f"Uraian contoh nomor {n}", f"{n},00"] for n in range(1, 400)]
    block = make_table_block(1, 0, rows, header_rows=1)
    parts = plan([block], cap=2000)
    assert len(parts) >= 3
    assert all(est_tokens(p.text) <= 2000 for p in parts)
    seen: list[str] = []
    expected_first = 1
    for part in parts:
        lines = part.text.split("\n")
        at = next(i for i, line in enumerate(lines) if CITATION.match(line))
        assert lines[at].endswith("of 400") and "table 400x3, 1 header row; rows " in lines[at]
        span = lines[at].split("rows ")[-1].split(" of ")[0]
        first, last = (int(x) for x in span.split("-"))
        assert first == expected_first
        assert lines[at + 1] == "| row | c1: Nomor | c2: Uraian | c3: Nilai |"
        data = [line for line in lines[at + 3 :] if DATA_ROW.match(line)]
        assert len(data) >= 1
        seen += [line.split(" | ")[0] for line in data]
        expected_first = last + 1
    assert seen == [f"| r{n}" for n in range(2, 401)]
    assert expected_first == 401


def test_table_starting_in_header_rows_keeps_them_and_one_data_row() -> None:
    rows = [["A", "B"], ["C", "D"], *([f"x{n}", f"y{n}"] for n in range(300))]
    block = make_table_block(1, 0, rows, header_rows=2)
    parts = plan([block], cap=300)
    first = parts[0].text.split("\n")
    at = next(i for i, line in enumerate(first) if CITATION.match(line))
    assert "2 header rows; rows 1-" in first[at]
    assert any(line.startswith("| r3 |") for line in first)


def test_a_single_line_larger_than_the_cap_is_printed_whole() -> None:
    long_line = "w" * 20000  # 5000 tokens, the cap is 2000
    blocks = [
        make_block(1, 0, "before"),
        make_block(1, 1, long_line),
        make_block(1, 2, "after"),
    ]
    parts = plan(blocks, cap=2000)
    assert long_line in "".join(p.text for p in parts)
    big = [p for p in parts if long_line in p.text]
    assert len(big) == 1
    assert [est_tokens(p.text) <= 2000 for p in parts if p is not big[0]] == [True] * (
        len(parts) - 1
    )
    pieces = parse(parts)
    assert [p.id for p in pieces] == [b["id"] for b in blocks]
    assert all("lines" not in p.note for p in pieces)


def test_long_single_line_inside_a_code_block_is_not_cut() -> None:
    lines = ["a = 1", "b" * 12000, "c = 3"]
    block = make_block(1, 0, "\n".join(lines), kind="code", mono=True)
    parts = plan([block], cap=2000)
    pieces = parse(parts)
    assert [line for p in pieces for line in p.body] == lines
    assert "b" * 12000 in "".join(p.text for p in parts)


def test_no_part_exceeds_the_cap_on_a_mixed_document() -> None:
    blocks: list[Block] = []
    secs: list[Section] = []
    for chapter in range(6):
        start = len(blocks)
        for n in range(7):
            blocks.append(make_block(chapter + 1, len(blocks), tokens_text(300 + 90 * n)))
        blocks.append(make_block(chapter + 1, len(blocks), tokens_text(1500), kind="code"))
        secs.append(section(f"s{chapter + 1}", 1, f"Chapter {chapter + 1}", start, len(blocks)))
    parts = plan(blocks, secs, cap=2000)
    assert all(est_tokens(p.text) <= 2000 for p in parts)
    assert [p.number for p in parts] == list(range(1, len(parts) + 1))
    assert sum(p.blocks for p in parts) == len(blocks)


def test_same_input_twice_gives_equal_parts() -> None:
    blocks = [make_block(1, n, tokens_text(900 + 37 * n)) for n in range(30)]
    secs = [section(f"s{n}", 1, f"S{n}", n * 5, n * 5 + 5) for n in range(6)]
    assert plan(blocks, secs, cap=2000) == plan(blocks, secs, cap=2000)
