"""Search over footnote and reference blocks (invented data only)."""

from pathlib import Path

import pytest

from analyze_document_axi.contracts import Block, PageRecord
from analyze_document_axi.search import SEARCH_KINDS, parse_terms, search_blocks
from helpers import (
    make_block,
    make_footnote_block,
    make_job,
    make_reference_block,
    run_cli,
    with_notes,
)

JOB = "0123456789abcdef"


def find(blocks: list[Block], *words: str, kinds: tuple[str, ...] = SEARCH_KINDS) -> list[int]:
    found = search_blocks(blocks, parse_terms(words), kinds=kinds)
    return [hit.index for hit in found.hits]


def _document() -> list[Block]:
    note = make_footnote_block(
        1, 2, "1 Code is at github.com/invented/repo and the en-\ntailment data.", markers=["1"]
    )
    return [
        with_notes(make_block(1, 0, "We publish code on github for everyone.1"), ("1", note)),
        make_block(1, 1, "Overview", kind="heading"),
        note,
        make_reference_block(
            2,
            0,
            "Doe, A. 2020. Models of entail-\nment. arXiv preprint github.",
            entry=1,
            starts=[{"line": 0, "entry": 1, "label": None}],
        ),
    ]


def test_the_kinds_are_frozen() -> None:
    assert SEARCH_KINDS == ("text", "heading", "code", "table", "caption", "footnote", "reference")


def test_all_kinds_by_default() -> None:
    blocks = _document()
    assert find(blocks, "github") == [0, 2, 3]
    assert [blocks[i]["kind"] for i in find(blocks, "github")] == ["text", "footnote", "reference"]


def test_footnotes_only() -> None:
    assert find(_document(), "github", kinds=("footnote",)) == [2]


def test_reference_list_only() -> None:
    assert find(_document(), "arXiv", kinds=("reference",)) == [3]
    assert find(_document(), "arXiv", kinds=("footnote",)) == []


def test_word_split_in_a_footnote_and_in_a_reference_entry() -> None:
    blocks = _document()
    assert find(blocks, "entailment") == [2, 3]
    assert find(blocks, "en-") == [2]  # the hyphen as written
    assert find(blocks, "entail-") == [3]
    assert find(blocks, "entailment", kinds=("reference",)) == [3]


def test_the_stored_text_stays_unchanged() -> None:
    blocks = _document()
    found = search_blocks(blocks, parse_terms(["entailment"]))
    assert "en-\ntailment" in found.hits[0].block["text"]


def test_a_text_only_document_has_the_same_hits_with_the_new_kinds() -> None:
    blocks = [
        make_block(1, 0, "Gradient clipping helps."),
        make_block(1, 1, "Training", kind="heading"),
        make_block(1, 2, "clip_norm = 1.0", kind="code", mono=True),
    ]
    old = ("text", "heading", "code", "table", "caption")
    assert find(blocks, "clip") == find(blocks, "clip", kinds=old) == [0, 2]


# --- through the command ---------------------------------------------------------------------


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


def test_kind_footnote_through_the_command(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _job(home)
    code, doc = run_cli(["search", JOB, "github", "--kind", "footnote"], capsys)
    assert code == 0
    assert doc["matches"] == {"footnote": 1}
    assert [(h["id"], h["kind"]) for h in doc["hits"]] == [(blocks[2]["id"], "footnote")]


def test_kind_reference_through_the_command(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _job(home)
    code, doc = run_cli(["search", JOB, "arXiv", "--kind", "reference"], capsys)
    assert code == 0
    assert [(h["id"], h["kind"]) for h in doc["hits"]] == [(blocks[3]["id"], "reference")]


def test_all_kinds_count_the_three_blocks(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home)
    code, doc = run_cli(["search", JOB, "github"], capsys)
    assert code == 0
    assert doc["matches"] == {
        "text": 1,
        "heading": 0,
        "code": 0,
        "table": 0,
        "caption": 0,
        "footnote": 1,
        "reference": 1,
    }
    assert {h["kind"] for h in doc["hits"]} == {"text", "footnote", "reference"}


def test_unknown_kind_names_the_two_new_kinds(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home)
    code, doc = run_cli(["search", JOB, "x", "--kind", "image"], capsys)
    assert code == 2
    assert "valid kinds: text, heading, code, table, caption, footnote, reference" in doc["error"]


def test_figure_is_not_a_search_kind(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home)
    code, doc = run_cli(["search", JOB, "x", "--kind", "figure"], capsys)
    assert code == 2
    assert "footnote, reference" in doc["error"]
    assert any(f"figure {JOB}" in line for line in doc["help"])
