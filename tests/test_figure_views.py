"""Figure and caption blocks in `page`, `section` and `table` outputs (invented data only)."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block, PageRecord, Section
from analyze_document_axi.view import Fit, Shown, block_text, figure_pointer, make_entry
from helpers import (
    make_block,
    make_caption_block,
    make_figure_block,
    make_job,
    make_table_block,
    run_cli,
)

JOB = "0123456789abcdef"


def _job(home: Path, blocks: list[Block], sections: Sequence[Section] = ()) -> None:
    pages: list[PageRecord] = [
        {"page": n, "label": str(n), "width": 432, "height": 648, "rotation": 0, "blocks": 0}
        for n in range(1, max(b["page"] for b in blocks) + 1)
    ]
    for record in pages:
        record["blocks"] = sum(1 for b in blocks if b["page"] == record["page"])
    make_job(
        home,
        pages=pages,
        blocks=blocks,
        sections=sections,
        toc_source="bookmarks" if sections else "none",
    )


def _captioned() -> tuple[Block, Block]:
    """A 300x200 image and its caption `Figure 2: Results`, linked to each other."""
    figure = make_figure_block(1, 1, bbox=(72, 100, 372, 300), name="Figure 2")
    caption = make_caption_block(
        1,
        2,
        "Figure 2: Results",
        name="Figure 2",
        number="2",
        target=figure["id"],
        target_page=1,
        bbox=(72, 305, 372, 317),
    )
    info = figure.get("figure")
    assert info is not None
    info["caption"] = caption["id"]
    info["caption_page"] = 1
    return figure, caption


def _fit(block: Block) -> Fit:
    entry = make_entry(0, block)
    return Fit(shown=[Shown(entry, 0, len(entry.lines))], view_size=1, next=None)


# --- view.py ------------------------------------------------------------------------------------


def test_pointer_of_a_captioned_figure() -> None:
    figure, _ = _captioned()
    assert figure_pointer(figure) == "figure 300x200 pt (image), Figure 2"
    assert block_text(_fit(figure).shown[0]) == "figure 300x200 pt (image), Figure 2"


def test_pointer_without_a_caption_and_with_drawings() -> None:
    cover = make_figure_block(1, 0, bbox=(0, 0, 612, 792))
    assert figure_pointer(cover) == "figure 612x792 pt (image), no caption"
    drawn = make_figure_block(1, 0, bbox=(10, 10, 110.4, 60.6), graphics="mixed", name="Fig. 1")
    assert figure_pointer(drawn) == "figure 100x51 pt (mixed), Fig. 1"


def test_a_block_without_the_figure_key_reads_as_text() -> None:
    block = make_block(1, 0, "plain", kind="text")
    assert block_text(_fit(block).shown[0]) == "plain"


# --- page ---------------------------------------------------------------------------------------


def _page_blocks() -> list[Block]:
    figure, caption = _captioned()
    return [make_block(1, 0, "Intro text", bbox=(72, 60, 372, 72)), figure, caption]


def test_page_shows_the_figure_row_and_the_caption_row(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _page_blocks()
    _job(home, blocks)
    code, doc = run_cli(["page", JOB, "--page", "1"], capsys)
    assert code == 0
    rows = doc["blocks"]
    assert [r["kind"] for r in rows] == ["text", "figure", "caption"]
    assert rows[1]["id"] == blocks[1]["id"]
    assert rows[1]["bbox"] == "72,100,372,300"
    assert rows[1]["text"] == "figure 300x200 pt (image), Figure 2"
    assert rows[2]["text"] == "Figure 2: Results"
    assert "tables" not in doc


def test_page_row_of_a_figure_without_a_caption(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, [make_figure_block(1, 0, bbox=(0, 0, 612, 792))])
    _, doc = run_cli(["page", JOB, "--page", "1"], capsys)
    assert doc["blocks"][0]["text"] == "figure 612x792 pt (image), no caption"


def test_page_help_leads_to_the_figure_image(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _page_blocks()
    _job(home, blocks)
    _, doc = run_cli(["page", JOB, "--page", "1"], capsys)
    figure_id = blocks[1]["id"]
    assert (
        f"Run `analyze-document-axi figure {JOB} {figure_id} --image` to render that figure"
        in (doc["help"])
    )


def test_page_without_a_figure_has_no_figure_help(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, [make_block(1, 0, "Only text")])
    _, doc = run_cli(["page", JOB, "--page", "1"], capsys)
    assert not any("figure" in line for line in doc["help"])


def test_figure_help_follows_the_table_help_and_names_the_first_figure(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = make_table_block(1, 0, [("a", "b"), ("1", "2"), ("3", "4")], header_rows=1)
    first = make_figure_block(1, 1, bbox=(72, 200, 172, 260))
    second = make_figure_block(1, 2, bbox=(72, 300, 172, 360))
    _job(home, [table, first, second])
    _, doc = run_cli(["page", JOB, "--page", "1"], capsys)
    lines: list[str] = doc["help"]
    at_table = next(i for i, line in enumerate(lines) if f"table {JOB} {table['id']}" in line)
    at_figure = next(i for i, line in enumerate(lines) if "--image" in line)
    assert at_figure == at_table + 1
    assert first["id"] in lines[at_figure]
    assert second["id"] not in "".join(lines)


def test_figure_help_is_left_out_when_four_help_lines_precede_it(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Continue, section, furniture and table lines come first; the fifth line is cut."""
    table = make_table_block(1, 0, [("a", "b"), ("1", "2")], header_rows=1)
    header = make_block(1, 1, "Running head", furniture="header")
    figure = make_figure_block(1, 2, bbox=(72, 200, 172, 260))
    long_text = make_block(1, 3, "word " * 600, bbox=(72, 300, 372, 600))
    blocks = [table, header, figure, long_text]
    section: Section = {
        "id": "s1",
        "level": 1,
        "title": "Part",
        "parent": None,
        "page": 1,
        "label": "1",
        "source": "bookmark",
        "anchor": "matched",
        "start": 0,
        "end": len(blocks),
    }
    for block in blocks:
        block["section"] = "s1"
    _job(home, blocks, [section])
    _, doc = run_cli(["page", JOB, "--page", "1", "--max-tokens", "500"], capsys)
    lines: list[str] = doc["help"]
    assert len(lines) == 4
    assert any("table" in line and "box per cell" in line for line in lines)
    assert not any("--image" in line for line in lines)


def test_following_the_cursors_returns_every_block_once(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    figure, caption = _captioned()
    blocks = [
        make_block(1, 0, "line one\nline two\nline three " * 60, bbox=(72, 40, 372, 90)),
        figure,
        caption,
        make_block(1, 3, "after the figure\n" * 80, bbox=(72, 330, 372, 600)),
    ]
    _job(home, blocks)
    seen: list[str] = []
    outputs = 0
    argv = ["page", JOB, "--page", "1", "--max-tokens", "500"]
    for _ in range(40):
        _, doc = run_cli(argv, capsys)
        outputs += 1
        seen += [r["id"] for r in doc["blocks"]]
        if not doc["truncated"]:
            break
        argv = ["page", JOB, "--page", "1", "--max-tokens", "500", "--cursor", doc["next"]]
    ids = [b["id"] for b in blocks]
    assert outputs > 1
    assert list(dict.fromkeys(seen)) == ids
    assert figure["id"] in seen
    assert seen.count(figure["id"]) == 1
    assert seen.count(caption["id"]) == 1


# --- section ------------------------------------------------------------------------------------


def test_section_shows_the_figure_row_and_help(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = [
        make_block(1, 0, "Results", kind="heading", bbox=(72, 40, 200, 56)),
        *_captioned(),
    ]
    for block in blocks:
        block["section"] = "s1"
    section: Section = {
        "id": "s1",
        "level": 1,
        "title": "Results",
        "parent": None,
        "page": 1,
        "label": "1",
        "source": "bookmark",
        "anchor": "matched",
        "start": 0,
        "end": len(blocks),
    }
    _job(home, blocks, [section])
    code, doc = run_cli(["section", JOB, "s1"], capsys)
    assert code == 0
    assert [r["kind"] for r in doc["blocks"]] == ["heading", "figure", "caption"]
    assert doc["blocks"][1]["text"] == "figure 300x200 pt (image), Figure 2"
    assert any(
        f"figure {JOB} {blocks[1]['id']} --image" in line and "render that figure" in line
        for line in doc["help"]
    )


# --- table --------------------------------------------------------------------------------------


def _table_job(home: Path, *, captioned: bool) -> Block:
    table = make_table_block(
        1, 1, [("Task", "Score"), ("A", "1"), ("B", "2")], header_rows=1, top=120
    )
    blocks = [make_block(1, 0, "Intro", bbox=(72, 60, 372, 72)), table]
    if captioned:
        caption = _table_caption(table)
        blocks.append(caption)
    _job(home, blocks)
    return table


def _table_caption(table: Block) -> Block:
    return make_caption_block(
        1,
        2,
        "Table 2: Results on GLUE.",
        type="table",
        name="Table 2",
        number="2",
        target=table["id"],
        target_page=1,
        bbox=(72, 100, 372, 112),
    )


def _table(table: Block, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    code = cli.run(["table", JOB, table["id"]])
    out = capsys.readouterr().out
    assert code == 0
    doc: dict[str, Any] = toon_format.loads(out.strip())
    return doc


def test_table_names_its_caption(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    table = _table_job(home, captioned=True)
    doc = _table(table, capsys)
    keys = list(doc)
    assert doc["name"] == "Table 2"
    assert doc["caption"] == _table_caption(table)["id"]
    assert keys.index("columns") < keys.index("name") < keys.index("caption")
    assert keys.index("caption") < keys.index("source")


def test_table_without_a_caption_has_neither_field(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = _table_job(home, captioned=False)
    doc = _table(table, capsys)
    assert "name" not in doc
    assert "caption" not in doc


def test_a_figure_caption_does_not_name_a_table(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Only a caption whose target is this table counts, whatever its type says."""
    table = make_table_block(1, 1, [("Task", "Score"), ("A", "1")], header_rows=1)
    other = make_caption_block(
        1, 2, "Table 9: Elsewhere", type="table", name="Table 9", number="9", target=None
    )
    _job(home, [make_block(1, 0, "Intro"), table, other])
    doc = _table(table, capsys)
    assert "name" not in doc
    assert cli.run(["page", JOB, "--page", "1"]) == 0
    capsys.readouterr()
