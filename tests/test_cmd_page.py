from pathlib import Path

import pytest

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block, PageRecord, Section
from helpers import make_block, make_job, run_cli

JOB = "0123456789abcdef"
CODE = "def f(x):\n    if x:\n        return x + 1\n    return 0"


def _label(n: int) -> str:
    return ["i", "ii"][n - 1] if n <= 2 else str(n - 2)


def _pages(
    count: int, *, labels: bool = True, rotation: dict[int, int] | None = None
) -> list[PageRecord]:
    return [
        {
            "page": n,
            "label": _label(n) if labels else None,
            "width": 432,
            "height": 648,
            "rotation": (rotation or {}).get(n, 0),
            "blocks": 0,
        }
        for n in range(1, count + 1)
    ]


def _job(
    home: Path,
    blocks: list[Block],
    *,
    pages: list[PageRecord] | None = None,
    sections: list[Section] | None = None,
) -> None:
    records = pages if pages is not None else _pages(340)
    for record in records:
        record["blocks"] = sum(1 for b in blocks if b["page"] == record["page"])
    make_job(
        home,
        pages=records,
        blocks=blocks,
        sections=sections or [],
        toc_source="bookmarks" if sections else "none",
    )


def _book() -> list[Block]:
    code = make_block(3, 1, CODE, kind="code", bbox=(72, 150, 360, 210), mono=True)
    code["whitespace"] = "geometry"
    return [
        make_block(3, 0, "Chapter text", bbox=(72, 100, 360, 112)),
        code,
        make_block(3, 2, "Last paragraph", bbox=(72.04, 300, 360.5, 312.25)),
        make_block(4, 0, "Page four text"),
    ]


def test_physical_index_reports_page_pages_and_label(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, _book())
    code, doc = run_cli(["page", JOB, "--page", "3"], capsys)
    assert code == 0
    assert doc["page"] == 3
    assert doc["pages"] == 340
    assert doc["label"] == "1"
    assert doc["size"] == "432x648"
    assert "rotation" not in doc
    assert doc["file"] == "book.pdf"
    assert doc["source"] == str((home / "jobs" / JOB / "blocks.json").absolute())
    assert Path(doc["source"]).is_file()
    assert doc["count"] == "3 of 3 total"
    assert doc["truncated"] is False
    assert "next" not in doc
    assert "hidden_furniture" not in doc
    keys = list(doc)
    assert keys[:9] == [
        "job",
        "file",
        "page",
        "pages",
        "label",
        "size",
        "source",
        "count",
        "truncated",
    ]
    assert keys.index("blocks") < keys.index("rebuilt_whitespace") < keys.index("help")


def test_label_gives_the_output_of_the_physical_page(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, _book())
    _, by_page = run_cli(["page", JOB, "--page", "3"], capsys)
    code, by_label = run_cli(["page", JOB, "--label", "1"], capsys)
    assert code == 0
    assert by_label["page"] == 3
    assert {k: v for k, v in by_label.items() if k != "help"} == {
        k: v for k, v in by_page.items() if k != "help"
    }


def test_rotation_is_shown_only_when_not_zero(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, _book(), pages=_pages(5, rotation={3: 90}))
    _, doc = run_cli(["page", JOB, "--page", "3"], capsys)
    assert doc["rotation"] == 90


def test_page_out_of_range_states_the_valid_range(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, _book())
    for bad in ("999", "0", "-4"):
        code, doc = run_cli(["page", JOB, "--page", bad], capsys)
        assert code == 1
        assert "1 to 340" in doc["error"]
        assert doc["help"]


def test_label_not_found_or_not_defined(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _book())
    code, doc = run_cli(["page", JOB, "--label", "47x"], capsys)
    assert code == 1
    assert "no page has the label 47x" in doc["error"]
    assert any("--page" in line for line in doc["help"])

    _job(home, _book(), pages=_pages(340, labels=False))
    code, doc = run_cli(["page", JOB, "--label", "1"], capsys)
    assert code == 1
    assert "defines no page labels" in doc["error"]
    assert any("--page" in line for line in doc["help"])


def test_label_on_several_pages_lists_them(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pages = _pages(340)
    pages[214]["label"] = "1"  # physical page 215 repeats label "1"
    _job(home, _book(), pages=pages)
    code, doc = run_cli(["page", JOB, "--label", "1"], capsys)
    assert code == 1
    assert "3" in doc["error"] and "215" in doc["error"]
    assert any("--page 3" in line for line in doc["help"])
    assert any("--page 215" in line for line in doc["help"])


def test_exactly_one_of_page_and_label(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _book())
    for argv in (["page", JOB], ["page", JOB, "--page", "3", "--label", "1"]):
        code, doc = run_cli(argv, capsys)
        assert code == 2
        assert "exactly one" in doc["error"]
    assert run_cli(["page", JOB, "--page", "three"], capsys)[0] == 2
    assert run_cli(["page", JOB, "--pgae", "3"], capsys)[0] == 2


def test_rows_hold_id_kind_bbox_and_unchanged_text(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _book()
    _job(home, blocks)
    _, doc = run_cli(["page", JOB, "--page", "3"], capsys)
    rows = doc["blocks"]
    assert [list(r) for r in rows] == [["id", "kind", "bbox", "text"]] * 3
    assert [r["id"] for r in rows] == [b["id"] for b in blocks[:3]]
    assert [r["kind"] for r in rows] == ["text", "code", "text"]
    assert rows[0]["bbox"] == "72,100,360,112"
    assert rows[2]["bbox"] == "72,300,360.5,312.2"
    assert rows[1]["text"] == CODE
    assert "    if x:" in rows[1]["text"].split("\n")
    assert "        return x + 1" in rows[1]["text"].split("\n")


def test_rebuilt_whitespace_names_the_block(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _book()
    _job(home, blocks)
    _, doc = run_cli(["page", JOB, "--page", "3"], capsys)
    assert doc["rebuilt_whitespace"] == [blocks[1]["id"]]
    _, other = run_cli(["page", JOB, "--page", "4"], capsys)
    assert "rebuilt_whitespace" not in other


def test_furniture_is_hidden_by_default_and_shown_on_request(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = [
        make_block(14, 0, "Running header", furniture="header"),
        make_block(14, 1, "Body text"),
        make_block(14, 2, "212", furniture="footer"),
    ]
    _job(home, blocks)
    _, doc = run_cli(["page", JOB, "--page", "14"], capsys)
    assert [r["text"] for r in doc["blocks"]] == ["Body text"]
    assert doc["hidden_furniture"] == 2
    assert doc["count"] == "1 of 1 total"
    assert any("--furniture" in line for line in doc["help"])
    _, shown = run_cli(["page", JOB, "--page", "14", "--furniture"], capsys)
    assert [r["kind"] for r in shown["blocks"]] == ["header", "text", "footer"]
    assert "hidden_furniture" not in shown


def test_page_without_text_is_an_empty_state(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, _book())
    code, doc = run_cli(["page", JOB, "--page", "5"], capsys)
    assert code == 0
    assert doc["message"] == "page 5 holds 0 text blocks"
    assert doc["count"] == "0 of 0 total"
    assert doc["truncated"] is False
    assert "blocks" not in doc
    assert "hidden_furniture" not in doc
    assert list(doc).index("count") < list(doc).index("truncated") < list(doc).index("message")
    assert any("--page 6" in line for line in doc["help"])
    code, doc = run_cli(["page", JOB, "--page", "5", "--cursor", "c0.0"], capsys)
    assert code == 2


def test_page_with_only_furniture_says_how_many_are_hidden(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, [make_block(2, 0, "ii", furniture="footer")])
    code, doc = run_cli(["page", JOB, "--page", "2"], capsys)
    assert code == 0
    assert doc["message"] == "page 2 holds 0 text blocks"
    assert doc["count"] == "0 of 0 total"
    assert doc["truncated"] is False
    assert doc["hidden_furniture"] == 1
    assert any("--furniture" in line for line in doc["help"])


def _long_page(count: int = 40) -> list[Block]:
    return [
        make_block(
            3, i, f"Paragraph {i}: " + "text of the paragraph " * 12, bbox=(72, 40 + i, 360, 52 + i)
        )
        for i in range(count)
    ] + [make_block(4, 0, "Next page")]


def test_truncated_page_has_next_cursor_and_the_command_that_continues(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _long_page()
    _job(home, blocks)
    code, doc = run_cli(["page", JOB, "--page", "3", "--max-tokens", "800"], capsys)
    assert code == 0
    shown = len(doc["blocks"])
    assert 0 < shown < 40
    assert doc["truncated"] is True
    assert doc["count"] == f"{shown} of 40 total"
    assert doc["next"] == f"c{shown}.0"
    assert doc["help"][0] == (
        f"Run `analyze-document-axi page {JOB} --page 3 --cursor c{shown}.0 --max-tokens 800` "
        "to continue this page"
    )
    # the help line is a command of the CLI: run it
    argv = doc["help"][0].split("`")[1].split()[1:]
    code, more = run_cli(argv, capsys)
    assert code == 0
    assert more["blocks"][0]["id"] == blocks[shown]["id"]


def test_following_cursors_returns_each_block_once(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _long_page()
    _job(home, blocks)
    ids: list[str] = []
    cursor: str | None = None
    for _ in range(50):
        argv = ["page", JOB, "--label", "1", "--max-tokens", "800"]
        if cursor:
            argv += ["--cursor", cursor]
        code, doc = run_cli(argv, capsys)
        assert code == 0
        ids += [r["id"] for r in doc["blocks"]]
        if not doc["truncated"]:
            break
        cursor = doc["next"]
    assert ids == [b["id"] for b in blocks if b["page"] == 3]


def test_everything_fits_has_no_next_and_points_to_the_next_page(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, _book())
    _, doc = run_cli(["page", JOB, "--page", "3"], capsys)
    assert doc["truncated"] is False
    assert "next" not in doc
    assert any(f"page {JOB} --page 4" in line for line in doc["help"])


def test_cursor_into_another_page_is_a_usage_error(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _long_page()
    _job(home, blocks)
    other = next(i for i, b in enumerate(blocks) if b["page"] == 4)
    code, doc = run_cli(["page", JOB, "--page", "3", "--cursor", f"c{other}.0"], capsys)
    assert code == 2
    assert "not in this view" in doc["error"]
    assert run_cli(["page", JOB, "--page", "3", "--cursor", "banana"], capsys)[0] == 2
    assert run_cli(["page", JOB, "--page", "3", "--cursor", "c0.9"], capsys)[0] == 2


def test_cursor_on_a_hidden_furniture_block_is_outside_the_view(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, [make_block(1, 0, "head", furniture="header"), make_block(1, 1, "body")])
    assert run_cli(["page", JOB, "--page", "1", "--cursor", "c0.0"], capsys)[0] == 2
    assert run_cli(["page", JOB, "--page", "1", "--cursor", "c0.0", "--furniture"], capsys)[0] == 0


def test_code_block_larger_than_the_budget_is_cut_at_a_line(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    listing = "\n".join(f"    value_{n} = {n}" for n in range(400))
    blocks = [
        make_block(3, 0, "Intro"),
        make_block(3, 1, listing, kind="code", mono=True),
        make_block(3, 2, "Outro"),
    ]
    _job(home, blocks)
    _, doc = run_cli(["page", JOB, "--page", "3", "--max-tokens", "800"], capsys)
    assert [r["id"] for r in doc["blocks"]] == [blocks[0]["id"]]
    assert doc["next"] == "c1.0"  # block that does not fit after others: cursor at its start
    _, doc = run_cli(
        ["page", JOB, "--page", "3", "--max-tokens", "800", "--cursor", "c1.0"], capsys
    )
    shown = len(doc["blocks"][0]["text"].split("\n"))
    assert doc["partial"] == {"block": blocks[1]["id"], "lines": f"1-{shown} of 400"}
    assert doc["next"] == f"c1.{shown}"
    assert doc["blocks"][0]["text"].split("\n")[-1] == f"    value_{shown - 1} = {shown - 1}"
    _, rest = run_cli(
        ["page", JOB, "--page", "3", "--max-tokens", "800", "--cursor", f"c1.{shown}"], capsys
    )
    assert rest["blocks"][0]["text"].split("\n")[0] == f"    value_{shown} = {shown}"
    assert rest["partial"]["lines"].startswith(f"{shown + 1}-")


def test_page_output_is_within_the_budget(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _long_page(100))
    assert cli.run(["page", JOB, "--page", "3", "--max-tokens", "800"]) == 0
    out = capsys.readouterr().out
    assert len(out) / 4 <= 800


def test_help_points_to_the_section_of_the_page(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _book()
    for block in blocks[:3]:
        block["section"] = "s2"
    section: Section = {
        "id": "s2",
        "level": 1,
        "title": "Chapter",
        "parent": None,
        "page": 3,
        "label": "1",
        "source": "bookmark",
        "anchor": "matched",
        "start": 0,
        "end": 3,
    }
    _job(home, blocks, sections=[section])
    _, doc = run_cli(["page", JOB, "--page", "3"], capsys)
    assert any(f"section {JOB} s2" in line for line in doc["help"])
    assert len(doc["help"]) <= 4


def test_help_lists_flags_and_examples(capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["page", "--help"], capsys)
    assert code == 0
    flags = " ".join(f["flag"] for f in doc["flags"])
    for name in ("--page", "--label", "--cursor", "--furniture", "--max-tokens"):
        assert name in flags
    assert 1 <= len(doc["examples"]) <= 3
    assert all(x.startswith("analyze-document-axi page") for x in doc["examples"])
