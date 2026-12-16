"""Tables of words end to end (add-word-table-rules U4): drawn PDFs, real commands.

Invented documents only, run in process through `cli.run`. A table framed by horizontal lines with
a caption, a framed table of running text, a ruled table whose rows have no lines between them, a
framed table over two pages, a frame without a caption and a framed table with an account column
that is redacted. Every PDF also holds text around the table: no word of the page may be lost or
doubled in the stored blocks.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import csv
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pymupdf
import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block, Table, TableChain
from analyze_document_axi.store import open_job
from helpers import Stroke, Text, grid_strokes, make_pdf


def call(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, dict[str, Any]]:
    """Run the CLI; returns the exit code, the raw stdout and stdout decoded as TOON."""
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip()) if out.strip() else {}


def index(pdf: Path, capsys: pytest.CaptureFixture[str]) -> str:
    code, _, summary = call(["index", str(pdf)], capsys)
    assert code == 0
    return str(summary["job"])


def tab(block: Block) -> Table:
    table = block["table"]
    assert table is not None
    return table


def chain_of(block: Block) -> TableChain:
    chain = tab(block).get("chain")
    assert chain is not None
    return chain


def tables_of(job: str) -> list[Block]:
    return [b for b in open_job(job).blocks() if b["kind"] == "table"]


def grid_of(block: Block) -> list[list[str]]:
    """The cell texts of a table block as rows (an empty string for a missing cell)."""
    table = tab(block)
    out = [[""] * table["cols"] for _ in range(table["rows"])]
    for cell in table["cells"]:
        out[cell["row"]][cell["col"]] = cell["text"]
    return out


def records_of(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.reader(handle))


def stored_words(job: str) -> Counter[str]:
    """Every word of the stored blocks: the text of each block, the cells of each table."""
    words: Counter[str] = Counter()
    for block in open_job(job).blocks():
        if block["table"] is not None:
            words.update(w for c in block["table"]["cells"] for w in c["text"].split())
        else:
            words.update(block["text"].split())
    return words


def printed_words(runs: Sequence[Text]) -> Counter[str]:
    return Counter(w for run in runs for w in run.text.split())


def hlines(ys: Sequence[float], x0: float, x1: float) -> list[Stroke]:
    return [(x0, y, x1, y) for y in ys]


def row_of(y: float, xs: Sequence[float], cells: Sequence[str], bold: bool = False) -> list[Text]:
    return [Text(x, y, t, "hebo" if bold else "helv") for x, t in zip(xs, cells, strict=True)]


# ---- a framed table of words with a caption -----------------------------------------------------

XS = (66.0, 136.0, 216.0)
TOOL_ROWS = (
    ("Ollama", "Open source", "Needs a shell"),
    ("LM Studio", "Friendly UI", "Closed code"),
    ("Jan", "Clean UI", "Fewer models"),
)
TOOL_HEAD = ("Tool", "Strength", "Weakness")
BEFORE = Text(60, 80, "Three tools were tried on one small laptop.")
AFTER = Text(60, 250, "Each tool ran without any network connection.")
CAPTION = "Table 2: Local tools"


def tool_runs(*, caption: bool = True, tail: bool = True) -> list[Text]:
    """The page of the framed table in reading order: heading, a sentence, the table, caption
    below it, a sentence."""
    runs = [Text(60, 60, "Local tools", "hebo", 12), BEFORE]
    runs += row_of(116, XS, TOOL_HEAD, True)
    for i, cells in enumerate(TOOL_ROWS):
        runs += row_of(144 + 18 * i, XS, cells)
    if caption:
        runs.append(Text(60, 212, CAPTION))
    return runs + ([AFTER] if tail else [])


TOOL_FRAME = hlines([100, 124, 192], 60, 300)


@pytest.fixture
def tools_job(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> str:
    return index(make_pdf(tmp_path / "t.pdf", [tool_runs()], strokes=[TOOL_FRAME]), capsys)


def test_a_framed_table_of_words_is_stored_with_its_caption(tools_job: str) -> None:
    (block,) = tables_of(tools_job)
    table = tab(block)
    assert (table["rows"], table["cols"], table["header_rows"]) == (4, 3, 1)
    assert table["source"] == "hrules" and table["columns"] == list(TOOL_HEAD)
    assert grid_of(block) == [list(TOOL_HEAD), *[list(r) for r in TOOL_ROWS]]
    blocks = open_job(tools_job).blocks()
    (caption,) = [b for b in blocks if b["kind"] == "caption"]
    info = caption.get("caption")
    assert caption["text"] == CAPTION and info is not None and info["target"] == block["id"]
    assert (info["type"], info["number"]) == ("table", "2")
    assert [b["kind"] for b in blocks] == ["heading", "text", "table", "caption", "text"]


def test_no_word_around_the_framed_table_is_lost_or_doubled(tools_job: str) -> None:
    runs = tool_runs()
    assert stored_words(tools_job) == printed_words(runs)
    text = [b["text"] for b in open_job(tools_job).blocks() if b["kind"] != "table"]
    assert BEFORE.text in text and AFTER.text in text and CAPTION in text


def test_table_lookup_and_csv_of_a_framed_table(
    tools_job: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (block,) = tables_of(tools_job)
    code, _, listing = call(["table", tools_job], capsys)
    assert code == 0 and [t["id"] for t in listing["tables"]] == [block["id"]]
    assert (listing["tables"][0]["rows"], listing["tables"][0]["cols"]) == (4, 3)
    code, _, one = call(["table", tools_job, block["id"]], capsys)
    assert code == 0 and one["size"] == "4x3" and one["header_rows"] == 1
    shown = {(c["row"], c["col"]): c["text"] for c in one["cells"]}
    assert shown[(2, 1)] == "Ollama" and shown[(3, 3)] == "Closed code"  # rows and columns from 1
    assert shown[(1, 1)] == "Tool" and len(shown) == 12 and one["name"] == "Table 2"
    assert one["caption"] == next(
        b["id"] for b in open_job(tools_job).blocks() if b["kind"] == "caption"
    )
    target = tmp_path / "t.csv"
    code, _, out = call(["table", tools_job, block["id"], "--csv", str(target)], capsys)
    assert code == 0 and out["records"] == 4 and out["fields"] == 12
    assert records_of(target) == [list(TOOL_HEAD), *[list(r) for r in TOOL_ROWS]]


def test_page_search_and_export_name_the_framed_table(
    tools_job: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (block,) = tables_of(tools_job)
    _, _, page = call(["page", tools_job, "--page", "1"], capsys)
    (entry,) = page["tables"]
    assert (entry["id"], entry["size"], entry["header_rows"]) == (block["id"], "4x3", 1)
    assert entry["rows"][1] == {
        "Tool": "LM Studio",
        "Strength": "Friendly UI",
        "Weakness": "Closed code",
    }
    assert "table 4x3, see tables" in [b["text"] for b in page["blocks"]]
    code, _, hits = call(["search", tools_job, "Closed code"], capsys)
    assert code == 0 and hits["hits"][0]["id"] == block["id"] and hits["hits"][0]["page"] == 1
    assert hits["hits"][0]["cell"].startswith("r")
    out = tmp_path / "pack"
    assert call(["export", tools_job, "--out", str(out)], capsys)[0] == 0
    text = "\n".join(p.read_text(encoding="utf-8") for p in sorted(out.rglob("*.md")))
    assert "table 4x3, 1 header row" in text
    assert "Fewer models" in text and text.count(CAPTION) >= 1
    assert BEFORE.text in text and AFTER.text in text


# ---- a frame without a caption ------------------------------------------------------------------


def test_a_page_with_a_frame_and_no_caption_keeps_its_blocks(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = tool_runs(caption=False)
    framed = index(make_pdf(tmp_path / "f.pdf", [runs], strokes=[TOOL_FRAME]), capsys)
    plain = index(make_pdf(tmp_path / "p.pdf", [runs]), capsys)
    assert framed != plain and tables_of(framed) == [] and tables_of(plain) == []
    blocks = [(b["kind"], b["text"], b["bbox"]) for b in open_job(framed).blocks()]
    assert blocks == [(b["kind"], b["text"], b["bbox"]) for b in open_job(plain).blocks()]
    assert stored_words(framed) == printed_words(runs)
    code, _, page = call(["page", framed, "--page", "1"], capsys)
    assert code == 0 and "tables" not in page


# ---- a framed table of running text --------------------------------------------------------------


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


PARAGRAPHS = (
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
)


def findings_runs() -> tuple[list[Text], list[Stroke], list[tuple[str, str]]]:
    runs = [Text(60, 80, "The findings of the first round are set out below."), BEFORE]
    runs += [Text(66, 116, "Finding", "hebo"), Text(226, 116, "Note", "hebo")]
    rules = [100.0, 124.0]
    top, expected = 124.0, []
    for left, right in PARAGRAPHS:
        a, b = wrap(left, 110), wrap(right, 70)
        assert 4 <= len(a) <= 8 and len(b) >= 2
        for i, line in enumerate(a):
            runs.append(Text(66, top + 14 + 12 * i, line))
        for i, line in enumerate(b):
            runs.append(Text(226, top + 14 + 12 * i, line))
        top += 14 + 12 * len(a) + 4
        rules.append(top)
        expected.append((" ".join(a), " ".join(b)))
    runs += [Text(60, top + 18, "Table 4: Findings"), Text(60, top + 50, AFTER.text)]
    return runs, hlines(rules, 60, 300), expected


def test_a_framed_table_of_running_text_has_one_row_per_paragraph(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs, strokes, expected = findings_runs()
    job = index(make_pdf(tmp_path / "r.pdf", [runs], strokes=[strokes]), capsys)
    (block,) = tables_of(job)
    assert (tab(block)["rows"], tab(block)["cols"], tab(block)["header_rows"]) == (4, 2, 1)
    assert tab(block)["source"] == "hrules"
    assert grid_of(block)[1:] == [list(pair) for pair in expected]
    assert stored_words(job) == printed_words(runs)
    code, _, hits = call(["search", job, "Noise cut by a wide gap"], capsys)
    assert code == 0 and hits["hits"][0]["id"] == block["id"]
    target = tmp_path / "r.csv"
    assert call(["table", job, block["id"], "--csv", str(target)], capsys)[0] == 0
    assert records_of(target)[1:] == [list(pair) for pair in expected]


# ---- a ruled table whose rows have no lines between them ----------------------------------------

THREE = (60.0, 160.0, 290.0, 400.0)
ROW_WORDS = ("Alpha", "Beta", "Gamma", "Delta")


def unruled_runs() -> list[Text]:
    runs = [Text(60, 80, "Each tool is rated on three counts.")]
    runs += [Text(66, 116, "Tool"), Text(166, 116, "Strength"), Text(296, 116, "Weakness")]
    for x in THREE[:3]:
        runs += [Text(x + 6, 140 + 12 * i, word) for i, word in enumerate(ROW_WORDS)]
    return [*runs, AFTER]


def test_a_ruled_table_with_unruled_rows_gives_one_row_per_line(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = unruled_runs()
    strokes = grid_strokes(THREE, [100.0, 124.0, 210.0])  # lines below the header and around
    job = index(make_pdf(tmp_path / "g.pdf", [runs], strokes=[strokes]), capsys)
    (block,) = tables_of(job)
    assert (tab(block)["rows"], tab(block)["cols"], tab(block)["source"]) == (5, 3, "rulings")
    assert grid_of(block)[0] == ["Tool", "Strength", "Weakness"]
    assert [row[0] for row in grid_of(block)[1:]] == list(ROW_WORDS)
    assert [row[2] for row in grid_of(block)[1:]] == list(ROW_WORDS)
    assert stored_words(job) == printed_words(runs)
    target = tmp_path / "g.csv"
    code, _, out = call(["table", job, block["id"], "--csv", str(target)], capsys)
    assert code == 0 and out["records"] == 5 and len(records_of(target)) == 5
    code, _, hits = call(["search", job, "Gamma"], capsys)
    assert code == 0 and {h["id"] for h in hits["hits"]} == {block["id"]}


# ---- a framed table over two pages --------------------------------------------------------------


def two_page_runs() -> tuple[list[Text], list[Text]]:
    first = tool_runs(tail=False)  # a table that goes on ends its page
    more = (
        ("Llamafile", "One file", "Large file"),
        ("GPT4All", "Easy start", "Few options"),
        ("Koboldcpp", "Runs anywhere", "Plain screen"),
    )
    second = [Text(60, 90, "Table 2: Local tools (continued)")]
    second += row_of(116, XS, TOOL_HEAD, True)
    for i, cells in enumerate(more):
        second += row_of(144 + 18 * i, XS, cells)
    return first, [*second, Text(60, 250, "End of the tool survey.")]


def test_a_framed_table_over_two_pages_is_linked_as_a_chain(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first, second = two_page_runs()
    pdf = make_pdf(tmp_path / "c.pdf", [first, second], strokes=[TOOL_FRAME, TOOL_FRAME])
    job = index(pdf, capsys)
    head, later = tables_of(job)
    assert (head["page"], later["page"]) == (1, 2)
    assert [tab(b)["source"] for b in (head, later)] == ["hrules", "hrules"]
    assert chain_of(head)["part"] == 1 and chain_of(later)["part"] == 2
    assert chain_of(later)["head"] == head["id"] and chain_of(later)["before"] == head["id"]
    assert chain_of(later)["repeated_header"] == 1 and not chain_of(later)["split_row"]
    assert stored_words(job) == printed_words([*first, *second])
    _, _, chain = call(["table", job, later["id"], "--chain", "--max-tokens", "20000"], capsys)
    assert chain["table"] == head["id"] and chain["pages"] == "1-2" and chain["size"] == "8x3"
    assert chain["columns"] == list(TOOL_HEAD) and len(chain["cells"]) == 24
    target = tmp_path / "c.csv"
    _, _, out = call(["table", job, head["id"], "--csv", str(target), "--chain"], capsys)
    assert out["parts"] == 2 and out["dropped_header_rows"] == 1 and out["records"] == 7
    records = records_of(target)
    assert records[0] == list(TOOL_HEAD) and records[4] == ["Llamafile", "One file", "Large file"]
    _, _, listing = call(["table", job], capsys)
    assert [t["part"] for t in listing["tables"]] == ["1/2", "2/2"]


# ---- redaction ----------------------------------------------------------------------------------

ACCOUNTS = ("5501234567", "5507654321")
KEEP = "Gaji bulan ini"


def account_runs() -> list[Text]:
    xs = (66.0, 176.0, 276.0)
    runs = [Text(60, 80, "Transfers of the month are listed below.")]
    # the account comes first: the text-layer rule wants its column of numbers after the first
    runs += row_of(116, xs, ("No. Rekening Tujuan", "Keterangan", "Status"), True)
    runs += row_of(144, xs, (ACCOUNTS[0], KEEP, "Selesai"))
    runs += row_of(162, xs, (ACCOUNTS[1], "Listrik", "Tertunda"))
    return [*runs, Text(60, 198, "Table 3: Transfers"), AFTER]


def test_a_redacted_framed_table_holds_no_account_value(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = make_pdf(tmp_path / "a.pdf", [account_runs()], strokes=[hlines([100, 124, 174], 60, 340)])
    job = index(pdf, capsys)
    (block,) = tables_of(job)
    assert tab(block)["source"] == "hrules" and (tab(block)["rows"], tab(block)["cols"]) == (3, 3)
    assert [row[0] for row in grid_of(block)[1:]] == list(ACCOUNTS)
    out_pdf = tmp_path / "out.pdf"
    code, _, red = call(["redact", job, "--pdf-out", str(out_pdf)], capsys)
    assert code == 0 and red["entities"] == 2
    redacted = str(red["redacted_job"])
    (after,) = tables_of(redacted)
    cells = grid_of(after)
    assert all(row[0].startswith("<ACCOUNT_") for row in cells[1:])
    assert cells[1][1] == KEEP and cells[1][2] == "Selesai"
    texts = [
        call(["table", redacted, after["id"]], capsys)[1],
        call(["page", redacted, "--page", "1"], capsys)[1],
    ]
    csv_file = tmp_path / "t.csv"
    call(["table", redacted, after["id"], "--csv", str(csv_file)], capsys)
    texts.append(csv_file.read_text(encoding="utf-8"))
    pack = tmp_path / "pack"
    assert call(["export", redacted, "--out", str(pack)], capsys)[0] == 0
    texts += [p.read_text(encoding="utf-8") for p in pack.rglob("*") if p.is_file()]
    texts += [b["text"] for b in open_job(redacted).blocks()]
    for value in ACCOUNTS:
        assert all(value not in text for text in texts)
        assert "hits" not in call(["search", redacted, value], capsys)[2]
    with pymupdf.open(out_pdf) as doc:
        printed = "\n".join(str(p.get_text()) for p in doc)
    assert all(value not in printed for value in ACCOUNTS) and KEEP in printed
