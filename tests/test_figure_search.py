"""Search over caption blocks and figure blocks (invented data only)."""

from pathlib import Path

import pytest

from analyze_document_axi.contracts import Block, PageRecord
from analyze_document_axi.search import SEARCH_KINDS, parse_terms, search_blocks
from helpers import make_block, make_caption_block, make_figure_block, make_job, run_cli

JOB = "0123456789abcdef"
BIN = "analyze-document-axi"


def find(blocks: list[Block], *words: str, kinds: tuple[str, ...] = SEARCH_KINDS) -> list[int]:
    found = search_blocks(blocks, parse_terms(words), kinds=kinds)
    return [hit.index for hit in found.hits]


def _document() -> list[Block]:
    figure = make_figure_block(
        2, 1, bbox=(72, 120, 360, 300), name="Figure 1", caption="x", caption_page=2
    )
    caption = make_caption_block(
        2,
        2,
        "Figure 1: Validation loss over the sum-\nmaries of ten runs.",
        name="Figure 1",
        number="1",
        target=figure["id"],
        target_page=2,
    )
    return [
        make_block(1, 0, "Training shows a validation loss that falls."),
        make_block(2, 0, "Overview", kind="heading"),
        figure,
        caption,
        make_block(2, 3, "The loss is discussed below."),
    ]


def test_caption_is_a_search_kind_and_figure_is_not() -> None:
    assert "caption" in SEARCH_KINDS
    assert "figure" not in SEARCH_KINDS


def test_word_split_in_a_caption_is_found() -> None:
    blocks = _document()
    assert find(blocks, "summaries") == [3]
    assert find(blocks, "sum-") == [3]  # the hyphen as written


def test_hyphen_joining_stays_off_for_code() -> None:
    code = make_block(1, 0, "a-\nb", kind="code", mono=True)
    assert find([code], "ab") == []


def test_captions_only() -> None:
    blocks = _document()
    assert find(blocks, "validation", "loss") == [0, 3]
    assert find(blocks, "validation", "loss", kinds=("caption",)) == [3]


def test_figure_blocks_are_never_hits() -> None:
    blocks = _document()
    figure_index = 2
    assert blocks[figure_index]["kind"] == "figure"
    for words in (("Figure",), ("image",), ("1",), ("figure", "1")):
        assert figure_index not in find(blocks, *words)
        found = search_blocks(blocks, parse_terms(words), kinds=("figure", *SEARCH_KINDS))
        assert all(hit.block["kind"] != "figure" for hit in found.hits)


# --- through the command ----------------------------------------------------------------------


def _job(home: Path) -> list[Block]:
    blocks = _document()
    pages: list[PageRecord] = [
        {
            "page": n,
            "label": None,
            "width": 432,
            "height": 648,
            "rotation": 0,
            "blocks": sum(1 for b in blocks if b["page"] == n),
        }
        for n in (1, 2)
    ]
    make_job(home, pages=pages, blocks=blocks)
    return blocks


def test_caption_hit_row_counts_and_figure_help_line(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _job(home)
    code, doc = run_cli(["search", JOB, "validation", "loss"], capsys)
    assert code == 0
    assert doc["matches"] == {
        "text": 1,
        "heading": 0,
        "code": 0,
        "table": 0,
        "caption": 1,
        "footnote": 0,
        "reference": 0,
    }
    kinds = {h["id"]: h["kind"] for h in doc["hits"]}
    assert kinds[blocks[3]["id"]] == "caption"
    assert blocks[2]["id"] not in kinds
    assert any(f"{BIN} figure {JOB} {blocks[2]['id']}" in line for line in doc["help"])


def test_caption_only_search_through_the_command(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _job(home)
    code, doc = run_cli(["search", JOB, "summaries", "--kind", "caption"], capsys)
    assert code == 0
    assert [h["id"] for h in doc["hits"]] == [blocks[3]["id"]]
    assert set(doc["matches"]) == {"caption"}


def test_figure_help_line_follows_the_table_line_and_needs_a_figure(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _job(home)
    blocks[3]["caption"] = {  # type: ignore[typeddict-item]
        "type": "table",
        "name": "Table 1",
        "number": "1",
        "target": None,
        "target_page": None,
    }
    make_job(home, pages=_pages_of(), blocks=blocks)
    _, doc = run_cli(["search", JOB, "summaries"], capsys)
    assert not any(f"{BIN} figure" in line for line in doc["help"])


def _pages_of() -> list[PageRecord]:
    return [
        {"page": n, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 1}
        for n in (1, 2)
    ]


def test_unknown_kind_names_the_valid_kinds(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home)
    code, doc = run_cli(["search", JOB, "x", "--kind", "image"], capsys)
    assert code == 2
    for kind in ("text", "heading", "code", "table", "caption"):
        assert kind in doc["error"]
    assert not any(f"{BIN} figure" in line for line in doc["help"])


def test_figure_is_not_a_search_kind_and_points_to_the_figure_command(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home)
    code, doc = run_cli(["search", JOB, "x", "--kind", "figure"], capsys)
    assert code == 2
    for kind in ("text", "heading", "code", "table", "caption"):
        assert kind in doc["error"]
    assert any(f"{BIN} figure {JOB}" in line for line in doc["help"])
