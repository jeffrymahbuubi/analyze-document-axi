"""Tables framed by horizontal lines: rule B of add-word-table-rules (`specs/pdf-indexing`).

One test per scenario of "Tables framed by horizontal lines", "Rows inside a framed table" and
"Header rows of a framed table", on PDFs drawn with `make_pdf(..., strokes=...)` and read with
`read_pdf`. Every test asserts what the reader gave (fragments and rules) before it checks
`find_hruled`, so a scenario that the reader changed cannot pass for the wrong reason. The
refusals are in `test_table_hrules_guards.py`. Invented data only.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Sequence
from pathlib import Path

import pymupdf

from analyze_document_axi.contracts import Table
from analyze_document_axi.pdf.reader import RawPage, read_pdf
from analyze_document_axi.pdf.table_emit import Found
from analyze_document_axi.pdf.table_grid import grid_tables
from analyze_document_axi.pdf.table_hrules import (
    CAPTION_GAP,
    EXTENT_TOL,
    MIN_BODY_ROWS,
    MIN_FRAME_RULES,
    MIN_FRAME_WIDTH,
    TABLE_LABEL,
    find_hruled,
)
from analyze_document_axi.pdf.table_rows import Piece, build_rows, runs
from helpers import Stroke, Text, make_pdf


def page_of(
    tmp_path: Path,
    runs_: Sequence[Text],
    strokes: Sequence[Stroke],
    *,
    name: str = "frame.pdf",
    width: float = 432,
) -> RawPage:
    return read_pdf(make_pdf(tmp_path / name, [runs_], strokes=[strokes], width=width)).pages[0]


def pieces_of(page: RawPage) -> list[Piece]:
    return [Piece(i, ln) for i, ln in enumerate(page.lines) if ln.text.strip()]


def hlines(ys: Sequence[float], x0: float, x1: float) -> list[Stroke]:
    return [(x0, y, x1, y) for y in ys]


def framed(page: RawPage, taken: set[int] | None = None) -> list[Found]:
    return find_hruled(pieces_of(page), page.rules, taken or set())


def only(found: list[Found]) -> Table:
    assert len(found) == 1
    return found[0].table


def texts_of(table: Table) -> dict[tuple[int, int], str]:
    return {(c["row"], c["col"]): c["text"] for c in table["cells"]}


def grid_of(table: Table) -> list[list[str]]:
    """The cell texts as rows (an empty string for a missing cell)."""
    out = [[""] * table["cols"] for _ in range(table["rows"])]
    for (r, c), text in texts_of(table).items():
        out[r][c] = text
    return out


def assert_block_text(found: Found) -> None:
    """The invariants of every table block: lines, tabs and cell text; each fragment once."""
    table = found.table
    lines = found.text.split("\n")
    assert len(lines) == table["rows"]
    assert all(line.count("\t") == table["cols"] - 1 for line in lines)
    for cell in table["cells"]:
        assert lines[cell["row"]].split("\t")[cell["col"]] == cell["text"]
    indexes = [p.index for p in found.pieces]
    assert indexes == sorted(set(indexes))
    words = sorted(w for p in found.pieces for w in p.line.text.split())
    assert words == sorted(w for cell in table["cells"] for w in cell["text"].split())


def test_constants_are_the_frozen_ones() -> None:
    assert (MIN_FRAME_RULES, MIN_FRAME_WIDTH, EXTENT_TOL) == (3, 60.0, 4.0)
    assert (CAPTION_GAP, MIN_BODY_ROWS) == (40.0, 2)
    assert TABLE_LABEL.match("Table A.2 Results") and TABLE_LABEL.match("TABLE 3")
    assert not TABLE_LABEL.match("Tables 3") and not TABLE_LABEL.match("The Table 3")


# ---- Tables framed by horizontal lines --------------------------------------------------------

TOOLS = [
    Text(66, 116, "Tool", "hebo"),
    Text(136, 116, "Strength", "hebo"),
    Text(216, 116, "Weakness", "hebo"),
    Text(66, 144, "Ollama"),
    Text(136, 144, "Open source"),
    Text(216, 144, "Needs a shell"),
    Text(66, 162, "LM Studio"),
    Text(136, 162, "Friendly UI"),
    Text(216, 162, "Closed code"),
    Text(66, 180, "Jan"),
    Text(136, 180, "Clean UI"),
    Text(216, 180, "Fewer models"),
]
TOOLS_RULES = hlines([100, 124, 192], 60, 300)
CAPTION_BELOW = Text(60, 212, "Table 2: Local tools")


def tools_page(tmp_path: Path, extra: Sequence[Text] = (CAPTION_BELOW,)) -> RawPage:
    page = page_of(tmp_path, [*TOOLS, *extra], TOOLS_RULES)
    assert len(page.rules) == 3 and len(page.lines) == len(TOOLS) + len(extra)
    return page


def test_table_of_words(tmp_path: Path) -> None:
    page = tools_page(tmp_path)
    found = framed(page)
    table = only(found)
    assert (table["rows"], table["cols"], table["header_rows"]) == (4, 3, 1)
    assert table["columns"] == ["Tool", "Strength", "Weakness"]
    assert table["source"] == "hrules"
    assert grid_of(table)[1:] == [
        ["Ollama", "Open source", "Needs a shell"],
        ["LM Studio", "Friendly UI", "Closed code"],
        ["Jan", "Clean UI", "Fewer models"],
    ]
    assert len(table["cells"]) == 12 and all(c["span"] == 1 for c in table["cells"])
    assert_block_text(found[0])
    assert [p.index for p in found[0].pieces] == list(range(12))  # the caption stays text


def test_the_caption_may_stand_above_the_frame(tmp_path: Path) -> None:
    page = tools_page(tmp_path, [Text(60, 88, "Table 2: Local tools")])
    assert only(framed(page))["rows"] == 4


def test_the_caption_gap_is_measured_from_the_nearest_line(tmp_path: Path) -> None:
    near = tools_page(tmp_path, [Text(60, 192 + 40 + 8, "Table 2: Local tools")])  # 40 pt below
    far = tools_page(tmp_path, [Text(60, 192 + 40 + 12, "Table 2: Local tools")])
    assert only(framed(near))["rows"] == 4
    assert framed(far) == []


def test_two_rows_of_numbers(tmp_path: Path) -> None:
    runs_ = [
        Text(66, 116, "System", "hebo"),
        Text(146, 116, "Seen", "hebo"),
        Text(216, 116, "Unseen", "hebo"),
        Text(66, 144, "Base"),
        Text(146, 144, "61.2%"),
        Text(216, 144, "48.0%"),
        Text(66, 162, "Tuned"),
        Text(146, 162, "70.5%"),
        Text(216, 162, "66.1%"),
        Text(60, 198, "Table 5: Accuracy"),
    ]
    page = page_of(tmp_path, runs_, hlines([100, 124, 174], 60, 300))
    table = only(framed(page))
    assert (table["rows"], table["cols"], table["header_rows"]) == (3, 3, 1)
    assert table["columns"] == ["System", "Seen", "Unseen"]
    assert grid_of(table)[2] == ["Tuned", "70.5%", "66.1%"]


def test_a_framed_table_found_by_its_numbers_is_left_to_the_text_layer_rule(
    tmp_path: Path,
) -> None:
    runs_ = [Text(66, 116, "Model", "hebo"), Text(146, 116, "Score", "hebo")]
    runs_ += [Text(66, 144 + 18 * i, f"M{i}") for i in range(5)]
    runs_ += [Text(146, 144 + 18 * i, f"{70 + i}.5") for i in range(5)]
    runs_.append(Text(60, 250, "Table 3: Scores"))
    page = page_of(tmp_path, runs_, hlines([100, 124, 232], 60, 300))
    pieces = pieces_of(page)
    geometry = [f for run in runs(build_rows(pieces, None)) for f in grid_tables(run, page.height)]
    assert len(geometry) == 1 and geometry[0].table["source"] == "geometry"
    taken = {p.index for p in geometry[0].pieces}
    assert find_hruled(pieces, page.rules, taken) == []
    assert find_hruled(pieces, page.rules, {0}) == []  # one fragment of it is enough


def test_a_frame_with_the_first_fragment_taken_is_skipped_whole(tmp_path: Path) -> None:
    page = tools_page(tmp_path)
    assert framed(page, {5}) == []
    assert len(framed(page, {99})) == 1  # a fragment elsewhere is no bar


# ---- Rows inside a framed table ---------------------------------------------------------------


def wrap(text: str, room: float, size: float = 10.0) -> list[str]:
    """Greedy line breaks: every line is full, so each break is a wrap."""
    lines: list[str] = []
    for word in text.split():
        trial = f"{lines[-1]} {word}" if lines else word
        if lines and pymupdf.get_text_length(trial, fontname="helv", fontsize=size) <= room:
            lines[-1] = trial
        else:
            lines.append(word)
    return lines


def stacked(x: float, top: float, lines: Sequence[str], pitch: float = 12.0) -> list[Text]:
    return [Text(x, top + pitch * i, line) for i, line in enumerate(lines)]


PARAGRAPHS = [
    (
        "We ran the test on the new set and it was fine for all of the small cases we had in hand",
        "Held at a fair level on both sets",
    ),
    (
        "The old set gave a lot more noise so we did cut it down to the one part that was clean "
        "and then ran it all once more with a new seed",
        "Noise cut by a wide gap",
    ),
    (
        "A run on the full set took well over an hour but did not change the result by much at all",
        "Slow and no gain",
    ),
    (
        "Next we try to add more data and to check if the same trend holds for the rest of the "
        "tasks in the list that we did not use so far",
        "Open and left for later",
    ),
    (
        "In the end we kept the first set up as the one we use and we plan to look at the "
        "others at some later time",
        "Kept the first one",
    ),
]


def test_table_of_running_text(tmp_path: Path) -> None:
    runs_ = [Text(66, 116, "Finding", "hebo"), Text(226, 116, "Note", "hebo")]
    rules = [100.0, 124.0]
    top = 124.0
    expected: list[tuple[str, str]] = []
    for left, right in PARAGRAPHS:
        a, b = wrap(left, 110), wrap(right, 70)
        assert 4 <= len(a) <= 8 and len(b) >= 2
        runs_ += stacked(66, top + 14, a) + stacked(226, top + 14, b)
        top += 14 + 12 * len(a) + 4
        rules.append(top)
        expected.append((" ".join(a), " ".join(b)))
    runs_.append(Text(60, top + 18, "Table 4: Findings"))
    page = page_of(tmp_path, runs_, hlines(rules, 60, 300))
    found = framed(page)
    table = only(found)
    assert (table["rows"], table["cols"], table["header_rows"]) == (6, 2, 1)
    assert table["columns"] == ["Finding", "Note"]
    assert grid_of(table)[1:] == [list(pair) for pair in expected]
    assert_block_text(found[0])
    assert len(found[0].pieces) == len(runs_) - 1


def test_rows_of_numbers_in_one_band(tmp_path: Path) -> None:
    runs_ = [
        Text(66, 116, "Model", "hebo"),
        Text(146, 116, "Wins/Total", "hebo"),
        Text(236, 116, "Rate", "hebo"),
    ]
    rows = [
        ("Alpha", "49/31", "61%"),
        ("Beta", "40/40", "50%"),
        ("Gamma", "36/44", "45%"),
        ("Delta", "52/28", "65%"),
        ("Omega", "58/22", "72%"),
        ("Sigma", "31/49", "39%"),
    ]
    for i, (a, b, c) in enumerate(rows):
        y = 144 + 18 * i
        runs_ += [Text(66, y, a), Text(146, y, b), Text(236, y, c)]
    runs_.append(Text(60, 280, "Table 6: Head to head"))
    page = page_of(tmp_path, runs_, hlines([100, 124, 252], 60, 300))
    table = only(framed(page))
    assert (table["rows"], table["cols"], table["header_rows"]) == (7, 3, 1)
    assert grid_of(table)[1:] == [list(r) for r in rows]


def test_rows_of_words_in_one_band(tmp_path: Path) -> None:
    runs_ = [Text(66, 116, "Tool", "hebo"), Text(176, 116, "Note", "hebo")]
    for i, (a, b) in enumerate(
        [("Ollama", "Open source"), ("LM Studio", "Friendly UI"), ("Jan", "Clean UI")]
    ):
        runs_ += [Text(66, 144 + 18 * i, a), Text(176, 144 + 18 * i, b)]
    runs_.append(Text(60, 210, "Table 7: Notes"))
    page = page_of(tmp_path, runs_, hlines([100, 124, 190], 60, 260))
    table = only(framed(page))
    assert (table["rows"], table["cols"], table["header_rows"]) == (4, 2, 1)
    assert grid_of(table)[1:] == [
        ["Ollama", "Open source"],
        ["LM Studio", "Friendly UI"],
        ["Jan", "Clean UI"],
    ]


def test_bands_may_differ_in_how_they_give_their_rows(tmp_path: Path) -> None:
    """A band of words, a band of numbers and a band of one row in one frame."""
    runs_ = [Text(66, 116, "Item", "hebo"), Text(176, 116, "Value", "hebo")]
    runs_ += [
        Text(66, 144, "Red"),
        Text(176, 144, "Warm"),
        Text(66, 162, "Blue"),
        Text(176, 162, "Cold"),
    ]
    runs_ += [
        Text(66, 192, "Pine"),
        Text(176, 192, "12"),
        Text(66, 210, "Oak"),
        Text(176, 210, "7"),
    ]
    runs_ += [Text(66, 240, "Total"), Text(176, 240, "19")]
    runs_.append(Text(60, 270, "Table 8: Mixed"))
    page = page_of(tmp_path, runs_, hlines([100, 124, 172, 220, 250], 60, 260))
    table = only(framed(page))
    assert (table["rows"], table["cols"], table["header_rows"]) == (6, 2, 1)
    assert grid_of(table)[1:][-1] == ["Total", "19"]


# ---- Header rows of a framed table ------------------------------------------------------------


def numbers(x: Sequence[float], top: float, rows: Sequence[Sequence[str]]) -> list[Text]:
    return [Text(x[c], top + 18 * r, t) for r, row in enumerate(rows) for c, t in enumerate(row)]


def test_header_on_two_lines(tmp_path: Path) -> None:
    runs_ = [
        Text(66, 118, "Source", "hebo"),
        Text(146, 112, "Unique", "hebo"),
        Text(146, 124, "docs", "hebo"),
        Text(226, 112, "Total", "hebo"),
        Text(226, 124, "pages", "hebo"),
    ]
    body = [["Web", "120", "460"], ["Books", "80", "930"], ["Papers", "45", "310"]]
    runs_ += numbers([66, 146, 226], 154, body)
    runs_.append(Text(60, 240, "Table 9: Sources"))
    page = page_of(tmp_path, runs_, hlines([100, 134, 200], 60, 300))
    table = only(framed(page))
    assert (table["rows"], table["cols"], table["header_rows"]) == (5, 3, 2)
    assert table["columns"] == ["Source", "Unique docs", "Total pages"]
    assert grid_of(table)[2:] == body
    assert grid_of(table)[0] == ["Source", "Unique", "Total"]


def test_heading_over_two_columns(tmp_path: Path) -> None:
    runs_ = [
        Text(204, 112, "XSum", "hebo"),
        Text(66, 126, "Task", "hebo"),
        Text(146, 126, "Prefer BART", "hebo"),
        Text(226, 126, "Prefer Baseline", "hebo"),
    ]
    body = [["News", "52%", "48%"], ["Blogs", "47%", "53%"], ["Notes", "61%", "39%"]]
    runs_ += numbers([66, 146, 226], 154, body)
    runs_.append(Text(60, 240, "Table 10: Preferences"))
    page = page_of(tmp_path, runs_, hlines([96, 134, 200], 60, 320))
    found = framed(page)
    table = only(found)
    assert (table["rows"], table["cols"], table["header_rows"]) == (5, 3, 2)
    assert table["columns"] == ["Task", "XSum Prefer BART", "XSum Prefer Baseline"]
    xsum = next(c for c in table["cells"] if c["text"] == "XSum")
    assert (xsum["row"], xsum["col"], xsum["span"]) == (0, 1, 2)
    assert_block_text(found[0])


def test_a_body_that_starts_with_a_number_has_no_header_rows(tmp_path: Path) -> None:
    runs_ = [Text(66, 116, "2021", "hebo"), Text(146, 116, "14", "hebo")]
    runs_ += numbers([66, 146], 144, [["2022", "18"], ["2023", "25"], ["2024", "31"]])
    runs_.append(Text(60, 222, "Table 11: Counts"))
    page = page_of(tmp_path, runs_, hlines([100, 124, 200], 60, 260))
    table = only(framed(page))
    assert (table["rows"], table["cols"], table["header_rows"]) == (4, 2, 0)


def test_booktabs_table_with_grouped_columns(tmp_path: Path) -> None:
    """A two-row header with group headings, short rules under them, and numbers below."""
    runs_ = [
        Text(146, 112, "Development", "hebo"),
        Text(236, 112, "Evaluation", "hebo"),
        Text(66, 128, "Method", "hebo"),
        Text(146, 128, "P", "hebo"),
        Text(190, 128, "R", "hebo"),
        Text(240, 128, "P", "hebo"),
        Text(284, 128, "R", "hebo"),
    ]
    body = [
        ["Rules", "81.2", "74.0", "79.9", "71.3"],
        ["Tagger", "85.5", "80.1", "84.0", "78.8"],
        ["Hybrid", "88.9", "83.7", "87.2", "82.0"],
    ]
    runs_ += numbers([66, 146, 190, 240, 284], 160, body)
    runs_.append(Text(60, 250, "Table 12: Scores by method"))
    rules = [*hlines([96, 142, 206], 60, 320), (140, 118, 220, 118), (232, 118, 312, 118)]
    page = page_of(tmp_path, runs_, rules)
    found = framed(page)
    table = only(found)
    assert (table["rows"], table["cols"], table["header_rows"]) == (5, 5, 2)
    assert table["columns"] == [
        "Method",
        "Development P",
        "Development R",
        "Evaluation P",
        "Evaluation R",
    ]
    assert_block_text(found[0])


def test_the_result_is_the_same_on_every_call(tmp_path: Path) -> None:
    page = tools_page(tmp_path)
    first, second = framed(page), framed(page)
    assert [(f.text, f.table) for f in first] == [(f.text, f.table) for f in second]
