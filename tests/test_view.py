from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block, CliError, PageRecord, Section, est_tokens
from analyze_document_axi.view import (
    Fit,
    bbox_text,
    filter_furniture,
    fit_view,
    format_cursor,
    locate,
    make_entry,
    parse_cursor,
)
from helpers import make_block, make_job

JOB = "0123456789abcdef"
BIG = 30  # index of the 400-line code block


def _blocks() -> list[Block]:
    blocks: list[Block] = []
    for i in range(60):
        page, order = 1 + i // 20, i % 20
        bbox = (72, 40 + order * 25, 360, 55 + order * 25)
        if i == BIG:
            text = "\n".join(f"{' ' * (4 * (n % 3))}step_{n} = compute({n})" for n in range(400))
            block = make_block(page, order, text, kind="code", bbox=bbox, mono=True)
            block["whitespace"] = "geometry"
        elif i % 5 == 3:
            text = "\n".join(f"line {n} of block {i}  " for n in range(3 + i % 4))
            block = make_block(page, order, text, bbox=bbox)
        else:
            text = f"Paragraph {i}. " + "lorem ipsum dolor sit amet " * (1 + i % 6)
            block = make_block(page, order, text.strip(), bbox=bbox)
        blocks.append(block)
    blocks[0]["furniture"] = "header"
    blocks[59]["furniture"] = "footer"
    return blocks


def _section() -> Section:
    return {
        "id": "s1",
        "level": 1,
        "title": "Everything",
        "parent": None,
        "page": 1,
        "label": "i",
        "source": "bookmark",
        "anchor": "matched",
        "start": 0,
        "end": 60,
    }


@pytest.fixture
def blocks(home: Path) -> list[Block]:
    data = _blocks()
    pages: list[PageRecord] = [
        {
            "page": n,
            "label": ["i", "ii", "1"][n - 1],
            "width": 432,
            "height": 648,
            "rotation": 0,
            "blocks": 20,
        }
        for n in (1, 2, 3)
    ]
    make_job(home, pages=pages, blocks=data, sections=[_section()], toc_source="bookmarks")
    return data


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[str, dict[str, Any]]:
    assert cli.run(argv) == 0
    raw = capsys.readouterr().out
    return raw, toon_format.loads(raw.strip())


def _follow(
    command: list[str], budget: int, capsys: pytest.CaptureFixture[str]
) -> list[tuple[str, dict[str, Any]]]:
    outputs: list[tuple[str, dict[str, Any]]] = []
    cursor: str | None = None
    for _ in range(3000):
        argv = [*command, "--max-tokens", str(budget)]
        if cursor is not None:
            argv += ["--cursor", cursor]
        raw, doc = _run(argv, capsys)
        outputs.append((raw, doc))
        if not doc["truncated"]:
            return outputs
        assert doc["next"] != cursor
        cursor = doc["next"]
    raise AssertionError("cursors did not reach the end")


def _check_follow(
    outputs: list[tuple[str, dict[str, Any]]], expected: list[Block], budget: int
) -> None:
    pieces: dict[str, list[str]] = {}
    order: list[str] = []
    lines_seen: dict[str, int] = {}
    for raw, doc in outputs:
        rows = doc["blocks"]
        single_line = len(rows) == 1 and "\n" not in rows[0]["text"]
        assert est_tokens(raw) <= budget or single_line
        assert est_tokens(raw.rstrip("\n")) <= budget or single_line
        assert doc["count"] == f"{len(rows)} of {doc['count'].split(' of ')[1]}"
        partial = doc.get("partial")
        for number, row in enumerate(rows):
            text: str = row["text"]
            if row["id"] not in pieces:
                order.append(row["id"])
                pieces[row["id"]] = []
                lines_seen[row["id"]] = 0
            count = len(text.split("\n"))
            if partial is not None and number == 0:
                first, rest = partial["lines"].split(" of ")[0].split("-")
                assert partial["block"] == row["id"]
                assert int(first) == lines_seen[row["id"]] + 1
                assert int(rest) - int(first) + 1 == count
            else:
                assert lines_seen[row["id"]] == 0  # only the first block may continue another
            lines_seen[row["id"]] += count
            pieces[row["id"]].append(text)
        assert doc["truncated"] == ("next" in doc)
    assert order == [b["id"] for b in expected]
    for block in expected:
        assert "\n".join(pieces[block["id"]]) == block["text"]


@pytest.mark.parametrize("budget", [500, 800, 4000])
def test_following_cursors_returns_every_line_once_in_section(
    blocks: list[Block], budget: int, capsys: pytest.CaptureFixture[str]
) -> None:
    outputs = _follow(["section", JOB, "s1"], budget, capsys)
    _check_follow(outputs, [b for b in blocks if b["furniture"] is None], budget)
    assert len(outputs) > 1
    assert all(doc["hidden_furniture"] == 2 for _, doc in outputs)


@pytest.mark.parametrize("budget", [500, 800, 4000])
def test_following_cursors_on_a_page_with_the_big_block(
    blocks: list[Block], budget: int, capsys: pytest.CaptureFixture[str]
) -> None:
    outputs = _follow(["page", JOB, "--page", "2"], budget, capsys)
    _check_follow(outputs, [b for b in blocks if b["page"] == 2], budget)


def test_big_code_block_is_cut_at_line_breaks_with_a_named_part(
    blocks: list[Block], capsys: pytest.CaptureFixture[str]
) -> None:
    _, doc = _run(["section", JOB, "s1", "--cursor", f"c{BIG}.0", "--max-tokens", "800"], capsys)
    assert doc["truncated"] is True
    assert doc["blocks"][0]["id"] == blocks[BIG]["id"]
    assert len(doc["blocks"]) == 1
    lines_shown = len(doc["blocks"][0]["text"].split("\n"))
    assert doc["partial"] == {"block": blocks[BIG]["id"], "lines": f"1-{lines_shown} of 400"}
    assert doc["next"] == f"c{BIG}.{lines_shown}"
    assert doc["rebuilt_whitespace"] == [blocks[BIG]["id"]]
    assert doc["blocks"][0]["text"] == "\n".join(blocks[BIG]["text"].split("\n")[:lines_shown])


def test_three_whole_blocks_then_cursor_at_the_start_of_the_fourth(
    blocks: list[Block], capsys: pytest.CaptureFixture[str]
) -> None:
    # blocks 27, 28 and 29 fit; the 400-line block does not, so the output ends before it
    _, doc = _run(["section", JOB, "s1", "--cursor", "c27.0", "--max-tokens", "800"], capsys)
    assert [r["id"] for r in doc["blocks"]] == [blocks[i]["id"] for i in (27, 28, 29)]
    assert doc["next"] == f"c{BIG}.0"
    assert "partial" not in doc


def test_a_single_line_larger_than_the_budget_is_shown_whole(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    long_line = "x" * 4000
    data = [make_block(1, 0, long_line), make_block(1, 1, "after")]
    page: PageRecord = {
        "page": 1,
        "label": None,
        "width": 432,
        "height": 648,
        "rotation": 0,
        "blocks": 2,
    }
    make_job(home, pages=[page], blocks=data)
    raw, doc = _run(["page", JOB, "--page", "1", "--max-tokens", "500"], capsys)
    assert est_tokens(raw) > 500
    assert doc["blocks"][0]["text"] == long_line
    assert len(doc["blocks"]) == 1
    assert doc["next"] == "c1.0"


def test_everything_fits_has_no_next_and_no_partial(
    blocks: list[Block], capsys: pytest.CaptureFixture[str]
) -> None:
    _, doc = _run(["section", JOB, "s1", "--cursor", "c1.0", "--max-tokens", "20000"], capsys)
    assert doc["truncated"] is False
    assert "next" not in doc
    assert "partial" not in doc


def test_cursor_format_and_parse() -> None:
    assert format_cursor(211, 0) == "c211.0"
    assert parse_cursor("c211.17", "page") == (211, 17)
    for bad in ("211.0", "c211", "c-1.0", "c1.x", "", "c1.2.3"):
        with pytest.raises(CliError) as caught:
            parse_cursor(bad, "page")
        assert caught.value.code == 2


def test_locate_rejects_blocks_outside_the_view_and_lines_past_the_end() -> None:
    entries = [make_entry(7, make_block(1, 0, "a\nb")), make_entry(9, make_block(1, 1, "c"))]
    assert locate(entries, (9, 0), "page") == (1, 0)
    assert locate(entries, (7, 1), "page") == (0, 1)
    for cursor in ((8, 0), (7, 2), (99, 0)):
        with pytest.raises(CliError) as caught:
            locate(entries, cursor, "page")
        assert caught.value.code == 2


def test_filter_furniture_counts_what_it_hides() -> None:
    entries = [
        make_entry(0, make_block(1, 0, "head", furniture="header")),
        make_entry(1, make_block(1, 1, "body")),
        make_entry(2, make_block(1, 2, "1", furniture="footer")),
    ]
    kept, hidden = filter_furniture(entries, furniture=False)
    assert [e.index for e in kept] == [1]
    assert hidden == 2
    kept, hidden = filter_furniture(entries, furniture=True)
    assert [e.index for e in kept] == [0, 1, 2]
    assert hidden == 0


def test_fit_view_keeps_whole_blocks_and_resumes_from_a_start() -> None:
    entries = [make_entry(i, make_block(1, i, f"block {i} " + "w " * 30)) for i in range(10)]

    def build(fit: Fit) -> tuple[dict[str, Any], list[str]]:
        rows = [{"text": s.text} for s in fit.shown]
        return {"count": fit.count, "next": fit.next, "blocks": rows}, []

    fit = fit_view(entries, build, 500)
    assert len(fit.shown) == 10 and fit.next is None
    fit = fit_view(entries, build, 80)
    assert 0 < len(fit.shown) < 10
    assert all(s.whole for s in fit.shown)
    assert fit.next == f"c{len(fit.shown)}.0"
    rest = fit_view(entries, build, 80, start=(len(fit.shown), 0))
    assert rest.shown[0].entry.index == len(fit.shown)


def test_bbox_text_is_one_short_string() -> None:
    assert bbox_text([72.0, 100.5, 360.0, 112.41]) == "72,100.5,360,112.4"
