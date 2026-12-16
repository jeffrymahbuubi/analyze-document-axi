"""`search` through the CLI, on invented documents built with `make_job`."""

import os
from pathlib import Path

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import Block, PageRecord, Section, est_tokens
from helpers import make_block, make_job, make_table_block, run_cli

JOB = "0123456789abcdef"
LABELS = {1: "i", 2: "ii", 3: "1", 4: "2"}
BIN = "analyze-document-axi"


@pytest.fixture(autouse=True)
def _register(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(COMMANDS, "search", "analyze_document_axi.commands.search")


def _section(sid: str, title: str, level: int, parent: str | None, start: int, end: int) -> Section:
    return {
        "id": sid,
        "level": level,
        "title": title,
        "parent": parent,
        "page": 2,
        "label": "ii",
        "source": "bookmark",
        "anchor": "matched",
        "start": start,
        "end": end,
    }


def _pages(blocks: list[Block]) -> list[PageRecord]:
    return [
        {
            "page": n,
            "label": LABELS[n],
            "width": 432,
            "height": 648,
            "rotation": 0,
            "blocks": sum(1 for b in blocks if b["page"] == n),
        }
        for n in LABELS
    ]


def _fixture(home: Path) -> list[Block]:
    """Block 0 holds no section; s1 = blocks 1-8, its subsection s2 = blocks 4-7; s3 = 9-10."""
    table = make_table_block(
        3,
        3,
        [
            ("Item", "Amount"),
            ("Bunga deposito", "104.166,67"),
            ("Biaya", "12.500,00"),
            ("Penjualan", "0,00"),
        ],
        header_rows=1,
    )
    blocks = [
        make_block(1, 0, "Title page of the invented handbook; tokens, tokens"),
        make_block(2, 0, "Chapter 2 Attention", kind="heading"),
        make_block(2, 1, "Attention is computed per token. Token counts matter."),
        make_block(2, 2, "Gradient clipping limits the gradient norm."),
        make_block(3, 0, "Section 2.1 Clipping", kind="heading"),
        make_block(
            3,
            1,
            "Clip the gradient when the norm grows. Learning rate of the optimizer; "
            "the rate of learning decays.",
        ),
        make_block(
            3,
            2,
            "learning_rate = 0.1\nmax_seq_length = 512\nuid = get_user_id()",
            kind="code",
            mono=True,
        ),
        table,
        make_block(3, 4, "Chapter 2 Attention", furniture="footer"),
        make_block(4, 0, "Chapter 3 Dropout", kind="heading"),
        make_block(4, 1, "Dropout is applied to the token embeddings; no gradient here."),
    ]
    for index, section in {
        1: "s1", 2: "s1", 3: "s1", 4: "s2", 5: "s2", 6: "s2", 7: "s2", 8: "s1", 9: "s3", 10: "s3",
    }.items():  # fmt: skip
        blocks[index]["section"] = section
    sections = [
        _section("s1", "Chapter 2", 1, None, 1, 9),
        _section("s2", "Section 2.1", 2, "s1", 4, 8),
        _section("s3", "Chapter 3", 1, None, 9, 11),
    ]
    make_job(home, pages=_pages(blocks), blocks=blocks, sections=sections, toc_source="bookmarks")
    return blocks


def _many(home: Path, text: str, count: int = 37) -> list[Block]:
    """`count` text blocks on page 1 that each hold the marker `zq`."""
    blocks = [
        make_block(1, i, text.format(n=i), bbox=(72, 100 + i, 360, 110 + i)) for i in range(count)
    ]
    make_job(home, pages=_pages(blocks), blocks=blocks)
    return blocks


def _tree(*roots: Path) -> dict[str, tuple[int, int]]:
    seen: dict[str, tuple[int, int]] = {}
    for root in roots:
        for base, dirs, files in os.walk(root):
            for name in [*dirs, *files]:
                path = Path(base, name)
                stat = path.stat()
                seen[str(path)] = (stat.st_size, stat.st_mtime_ns)
    return seen


# --- output shape ----------------------------------------------------------------------------


def test_output_fields_and_hit_row(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _fixture(home)
    code, doc = run_cli(["search", JOB, "gradient", "clipping"], capsys)
    assert code == 0
    assert list(doc) == ["job", "file", "terms", "matches", "source", "count", "hits", "help"]
    assert doc["job"] == JOB
    assert doc["file"] == "book.pdf"
    assert doc["terms"] == ["gradient", "clipping"]
    assert doc["source"] == str((home / "jobs" / JOB / "blocks.json").absolute())
    assert doc["count"] == "1 of 1 total"
    assert doc["hits"] == [
        {
            "id": blocks[3]["id"],
            "kind": "text",
            "page": 2,
            "label": "ii",
            "section": "s1",
            "bbox": "72,100,360,112",
            "cell": "",
            "snippet": "Gradient clipping limits the gradient norm.",
        }
    ]
    assert list(doc["hits"][0]) == [
        "id", "kind", "page", "label", "section", "bbox", "cell", "snippet"
    ]  # fmt: skip


def test_block_before_the_first_section_has_an_empty_section(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _fixture(home)
    _, doc = run_cli(["search", JOB, "handbook"], capsys)
    assert doc["hits"][0]["section"] == ""
    assert doc["hits"][0]["label"] == "i"


def test_table_hit_names_its_cell_and_box(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _fixture(home)
    code, doc = run_cli(["search", JOB, "bunga", "104.166,67"], capsys)
    assert code == 0
    [hit] = doc["hits"]
    assert hit["id"] == blocks[7]["id"]
    assert hit["kind"] == "table"
    assert hit["cell"] == "r2c1"  # leftmost cell with a term, 1-based
    assert hit["bbox"] == "72,112,152,122"  # the box of that cell
    assert hit["snippet"] == "Bunga deposito | 104.166,67"
    assert hit["section"] == "s2"


def test_several_rows_of_one_table_are_several_hits(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _fixture(home)
    _, doc = run_cli(["search", JOB, "0,00", "--sort", "page"], capsys)
    assert [(h["id"], h["cell"]) for h in doc["hits"]] == [
        (blocks[7]["id"], "r3c2"),
        (blocks[7]["id"], "r4c2"),
    ]


def test_matches_counts_every_searched_kind(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _fixture(home)
    _, doc = run_cli(["search", JOB, "gradient"], capsys)
    assert doc["matches"] == {
        "text": 3,
        "heading": 0,
        "code": 0,
        "table": 0,
        "caption": 0,
        "footnote": 0,
        "reference": 0,
    }
    _, doc = run_cli(["search", JOB, "attention", "--kind", "code,heading"], capsys)
    assert doc["matches"] == {"heading": 1, "code": 0}


# --- filters ---------------------------------------------------------------------------------


def test_kind_filter(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _fixture(home)
    _, doc = run_cli(["search", JOB, "learning_rate", "--kind", "code"], capsys)
    assert [h["kind"] for h in doc["hits"]] == ["code"]
    _, doc = run_cli(["search", JOB, "Dropout", "--kind", "heading"], capsys)
    assert [h["kind"] for h in doc["hits"]] == ["heading"]
    _, doc = run_cli(["search", JOB, "Dropout", "--kind", "code,table"], capsys)
    assert "hits" not in doc


def test_unknown_kind_is_a_usage_error_that_lists_the_valid_kinds(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _fixture(home)
    code, doc = run_cli(["search", JOB, "x", "--kind", "figure"], capsys)
    assert code == 2
    for kind in ("text", "heading", "code", "table"):
        assert kind in doc["error"]
    assert "figure" in doc["error"]


def test_section_filter_includes_subsections(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _fixture(home)
    _, doc = run_cli(["search", JOB, "gradient", "--section", "s1", "--sort", "page"], capsys)
    assert [h["id"] for h in doc["hits"]] == [blocks[3]["id"], blocks[5]["id"]]
    _, doc = run_cli(["search", JOB, "gradient", "--section", "S2"], capsys)
    assert [h["id"] for h in doc["hits"]] == [blocks[5]["id"]]
    _, doc = run_cli(["search", JOB, "gradient", "--section", "s3"], capsys)
    assert [h["id"] for h in doc["hits"]] == [blocks[10]["id"]]


def test_unknown_section_is_an_error_with_the_toc_command(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _fixture(home)
    code, doc = run_cli(["search", JOB, "x", "--section", "s999"], capsys)
    assert code == 1
    assert "s999" in doc["error"]
    assert f"`{BIN} toc {JOB}`" in doc["help"][0]


def test_exact_keeps_only_whole_tokens(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _fixture(home)
    _, doc = run_cli(["search", JOB, "user"], capsys)
    assert [h["id"] for h in doc["hits"]] == [blocks[6]["id"]]
    _, doc = run_cli(["search", JOB, "user", "--exact"], capsys)
    assert "hits" not in doc
    assert doc["message"] == "0 matches for user"
    _, doc = run_cli(["search", JOB, "Token", "--exact", "--sort", "page"], capsys)
    assert [h["id"] for h in doc["hits"]] == [blocks[2]["id"]]  # not `token` in block 10


def test_sort_rank_and_page(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _fixture(home)
    ids = [blocks[0]["id"], blocks[2]["id"], blocks[10]["id"]]
    _, doc = run_cli(["search", JOB, "token", "--sort", "page"], capsys)
    assert [h["id"] for h in doc["hits"]] == ids
    _, doc = run_cli(["search", JOB, "token"], capsys)  # whole tokens first, most occurrences
    assert [h["id"] for h in doc["hits"]] == [ids[1], ids[2], ids[0]]
    _, doc = run_cli(["search", JOB, "attention"], capsys)
    assert doc["hits"][0]["kind"] == "heading"


def test_headers_and_footers_are_counted_not_listed(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _fixture(home)
    _, doc = run_cli(["search", JOB, "attention"], capsys)
    assert list(doc)[:6] == ["job", "file", "terms", "matches", "hidden_furniture", "source"]
    assert doc["hidden_furniture"] == 1
    assert [h["kind"] for h in doc["hits"]] == ["heading", "text"]
    _, doc = run_cli(["search", JOB, "gradient"], capsys)
    assert "hidden_furniture" not in doc


# --- paging and budget -----------------------------------------------------------------------


def test_limit_and_offset_with_the_continuation_line(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _many(home, "alpha {n} zq")
    code, doc = run_cli(["search", JOB, "zq", "--limit", "5", "--sort", "page"], capsys)
    assert code == 0
    assert doc["count"] == "5 of 37 total"
    assert [h["id"] for h in doc["hits"]] == [b["id"] for b in blocks[:5]]
    assert doc["help"][0] == (
        f"Run `{BIN} search {JOB} zq --limit 5 --sort page --offset 5` for the next 32 hits"
    )
    _, doc = run_cli(["search", JOB, "zq", "--sort", "page", "--offset", "35"], capsys)
    assert doc["count"] == "2 of 37 total"
    assert [h["id"] for h in doc["hits"]] == [b["id"] for b in blocks[35:]]
    assert not any("--offset" in line for line in doc["help"])


def test_continuation_line_keeps_the_separator_last(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _many(home, "flag -x number {n}")
    _, doc = run_cli(["search", JOB, "--limit", "5", "--", "-x"], capsys)
    assert doc["count"] == "5 of 37 total"
    assert doc["terms"] == ["-x"]
    assert doc["help"][0].endswith("--offset 5 -- -x` for the next 32 hits")


def test_budget_is_kept_at_500_tokens(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _many(home, "alpha {n} " + "long filler words keep each snippet near its cap " * 3 + "zq")
    code = cli.run(["search", JOB, "zq", "--limit", "30", "--max-tokens", "500"])
    out = capsys.readouterr().out
    doc = toon_format.loads(out.strip())
    assert code == 0
    assert est_tokens(out) <= 500
    shown = len(doc["hits"])
    assert 1 <= shown < 30
    assert doc["count"] == f"{shown} of 37 total"
    assert f"--offset {shown}" in doc["help"][0]
    assert "--max-tokens 500" in doc["help"][0] or "--limit 30" in doc["help"][0]


# --- empty states ----------------------------------------------------------------------------


def test_nothing_found(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _fixture(home)
    code, doc = run_cli(["search", JOB, "zzzqqx"], capsys)
    assert code == 0
    assert list(doc) == ["job", "file", "terms", "matches", "source", "message", "help"]
    assert doc["message"] == "0 matches for zzzqqx"
    assert doc["matches"] == {
        "text": 0,
        "heading": 0,
        "code": 0,
        "table": 0,
        "caption": 0,
        "footnote": 0,
        "reference": 0,
    }
    assert doc["help"] == [f"Run `{BIN} toc {JOB}` for the table of contents"]


def test_phrase_that_only_matches_as_words_gets_a_help_line(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _fixture(home)
    code, doc = run_cli(["search", JOB, "rate learning", "--kind", "text"], capsys)
    assert code == 0
    assert "hits" not in doc
    assert doc["help"][0] == (
        f"Run `{BIN} search {JOB} --kind text rate learning` to search the words separately"
    )
    assert doc["help"][1] == f"Run `{BIN} toc {JOB}` for the table of contents"
    # a phrase whose words do not occur together either gets no such line
    _, doc = run_cli(["search", JOB, "zzzqqx plugh"], capsys)
    assert doc["help"] == [f"Run `{BIN} toc {JOB}` for the table of contents"]


def test_a_phrase_that_matches_gets_no_word_line(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _fixture(home)
    _, doc = run_cli(["search", JOB, "learning rate"], capsys)
    assert [h["kind"] for h in doc["hits"]] == ["text"]
    assert not any("separately" in line for line in doc["help"])


def test_offset_past_the_last_hit(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _fixture(home)
    code, doc = run_cli(["search", JOB, "gradient", "--offset", "10"], capsys)
    assert code == 0
    assert "hits" not in doc
    assert doc["message"] == "0 hits from offset 10 (3 in total)"
    assert doc["help"] == [f"Run `{BIN} search {JOB} gradient` to start from the first hit"]


def test_no_term_is_a_usage_error(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _fixture(home)
    assert run_cli(["search", JOB], capsys)[0] == 2
    code, doc = run_cli(["search", JOB, "", "  "], capsys)
    assert code == 2
    assert "term" in doc["error"]


def test_unknown_job_is_an_error(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _fixture(home)
    code, doc = run_cli(["search", "dead1234", "x"], capsys)
    assert code == 1
    assert "dead1234" in doc["error"]


def test_dash_terms(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    table = make_table_block(1, 0, [("Efek", "Laba"), ("Saham", "-225.000,00")])
    blocks = [table]
    make_job(home, pages=_pages(blocks), blocks=blocks)
    code, doc = run_cli(["search", JOB, "--", "-225.000,00"], capsys)
    assert code == 0
    assert [h["cell"] for h in doc["hits"]] == ["r2c2"]
    code, doc = run_cli(["search", JOB, "-1.5"], capsys)  # looks like a number: a term
    assert code == 0
    assert doc["message"] == "0 matches for -1.5"


# --- help lines ------------------------------------------------------------------------------


def test_help_points_to_the_section_and_the_page(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _fixture(home)
    _, doc = run_cli(["search", JOB, "gradient"], capsys)
    assert doc["help"] == [
        f"Run `{BIN} section {JOB} s1` to read its section",
        f"Run `{BIN} page {JOB} --page 2` to read its page",
    ]
    _, doc = run_cli(["search", JOB, "handbook"], capsys)  # block in no section
    assert doc["help"] == [f"Run `{BIN} page {JOB} --page 1` to read its page"]


def test_help_points_to_the_first_table_among_the_hits(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _fixture(home)
    _, doc = run_cli(["search", JOB, "bunga"], capsys)
    assert doc["help"] == [
        f"Run `{BIN} section {JOB} s2` to read its section",
        f"Run `{BIN} page {JOB} --page 3` to read its page",
        f"Run `{BIN} table {JOB} {blocks[7]['id']}` for a box per cell",
    ]


def test_help_has_one_to_three_examples_and_one_with_a_separator(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, doc = run_cli(["search", "--help"], capsys)
    assert code == 0
    assert doc["command"] == "search"
    assert 1 <= len(doc["examples"]) <= 3
    assert any(" -- " in example for example in doc["examples"])
    flags = " ".join(f["flag"] for f in doc["flags"])
    for flag in ("--kind", "--section", "--exact", "--sort", "--limit", "--offset"):
        assert flag in flags


# --- nothing written -------------------------------------------------------------------------


def test_search_writes_nothing(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _fixture(home)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    before = _tree(home, work)
    for argv in (
        ["search", JOB, "gradient"],
        ["search", JOB, "zzzqqx"],
        ["search", JOB, "bunga", "--section", "s1", "--exact"],
        ["search", JOB, "x", "--kind", "figure"],
    ):
        cli.run(argv)
        capsys.readouterr()
    assert _tree(home, work) == before
