"""`search` end to end: invented PDFs through `index` and `search`, with and without the PDF.

Two documents, both invented: a short book (bookmarks with a subsection, page labels, a running
head on seven pages, a code listing with a snake_case and a dotted name, a word hyphenated at a
line end) and the two-page statement of `statement_pages()`. Every command runs in process through
`cli.run`; the raw stdout is kept so outputs can be compared byte for byte.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import hashlib
import re
import shlex
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block
from analyze_document_axi.output import BIN
from analyze_document_axi.store import open_job
from helpers import (
    STATEMENT_SIZE,
    STATEMENT_TRANSACTIONS,
    Text,
    make_pdf,
    statement_pages,
)

PAGES = 8
RUNNING_HEAD = "The Invented Handbook"
TOC = [
    (1, "Chapter 1 Foundations", 2),
    (2, "1.1 Tokens", 3),
    (1, "Chapter 2 Practice", 5),
]
LABELS: list[dict[str, Any]] = [
    {"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1},
    {"startpage": 2, "prefix": "", "style": "D", "firstpagenum": 1},
]
HEADINGS = {
    1: ("Handbook Title", 24),
    2: ("Chapter 1 Foundations", 18),
    3: ("1.1 Tokens", 14),
    5: ("Chapter 2 Practice", 18),
}
HYPHENATED = (
    "Splitting text into units is called tokeni-",
    "zation and it comes before everything else in the",
    "pipeline of the invented system described here.",
)


def book_pdf(path: Path) -> Path:
    """The invented book: bookmarks, labels, a running head on pages 2-8, a listing, a split word"""
    pages: list[list[Text]] = []
    for n in range(1, PAGES + 1):
        runs = [Text(200, 620, f"Page {n}", size=8)]
        if n > 1:
            runs.append(Text(72, 40, RUNNING_HEAD, size=8))
        if n in HEADINGS:
            title, size = HEADINGS[n]
            runs.append(Text(72, 100, title, font="hebo", size=size))
        if n == 3:
            runs += [Text(72, 140 + 14 * i, line) for i, line in enumerate(HYPHENATED)]
            runs.append(Text(72, 200, "Body line 5 of physical page 3 discusses topic 3."))
        elif n == 4:
            runs += [
                Text(72, 140, "Set the limit (max seq length) in the configuration below."),
                Text(72, 160, "Body line 5 of physical page 4 discusses topic 4."),
                Text(72, 300, "max_seq_length = 512", font="cour"),
                Text(96, 312, "layer = torch.nn.Linear(4, 4)", font="cour"),
                Text(96, 324, "return layer", font="cour"),
            ]
        else:
            for i in range(6):
                line = f"Body line {i} of physical page {n} discusses topic {n}."
                runs.append(Text(72, 140 + 14 * i, line))
        pages.append(runs)
    return make_pdf(path, pages, toc=TOC, labels=LABELS)


def statement_pdf(path: Path) -> Path:
    return make_pdf(path, statement_pages(), width=STATEMENT_SIZE[0], height=STATEMENT_SIZE[1])


def call(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, dict[str, Any]]:
    """Run the CLI; returns the exit code, the raw stdout and stdout decoded as TOON."""
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip()) if out.strip() else {}


def index(pdf: Path, capsys: pytest.CaptureFixture[str]) -> str:
    code, _, summary = call(["index", str(pdf)], capsys)
    assert code == 0
    return str(summary["job"])


def commands_in(help_lines: list[Any]) -> list[list[str]]:
    """The `analyze-document-axi ...` commands in backticks of the help lines, as argv."""
    found = [m for line in help_lines for m in re.findall(r"`([^`]+)`", str(line))]
    argvs = [shlex.split(text)[1:] for text in found if text.startswith(f"{BIN} ")]
    return argvs


def snapshot(*roots: Path) -> dict[str, str]:
    """Every file under the roots with a content hash and its mtime: equal means untouched."""
    state: dict[str, str] = {}
    for root in roots:
        for path in sorted(root.rglob("*")):
            if path.is_file():
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                state[str(path)] = f"{digest}:{path.stat().st_mtime_ns}"
    return state


def hits_of(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return list(doc.get("hits", []))


def _block_of(job: str, block_id: str) -> Block:
    (block,) = [b for b in open_job(job).blocks() if b["id"] == block_id]
    return block


# ---- The book ---------------------------------------------------------------------------------


def test_hyphenated_word_is_found_and_the_text_stays_as_stored(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    for term in ("tokenization", "tokeni-"):
        code, _, doc = call(["search", job, term], capsys)
        assert code == 0
        (hit,) = hits_of(doc)
        assert (hit["kind"], hit["page"], hit["cell"]) == ("text", 3, "")
        stored = _block_of(job, hit["id"])
        assert "tokeni-\nzation" in stored["text"]  # stored text unchanged: hyphen and line break
    assert doc["matches"] == {
        "text": 1,
        "heading": 0,
        "code": 0,
        "table": 0,
        "caption": 0,
        "footnote": 0,
        "reference": 0,
    }
    assert doc["terms"] == ["tokeni-"]
    assert str(doc["file"]) == "book.pdf"


def test_identifiers_match_literally(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    code, _, doc = call(["search", job, "max_seq_length"], capsys)
    assert code == 0
    (hit,) = hits_of(doc)  # the paragraph holding `max seq length` is not a hit
    assert hit["kind"] == "code" and hit["page"] == 4
    assert doc["matches"] == {
        "text": 0,
        "heading": 0,
        "code": 1,
        "table": 0,
        "caption": 0,
        "footnote": 0,
        "reference": 0,
    }

    code, _, doc = call(["search", job, "torch.nn.Linear"], capsys)
    assert code == 0
    (dotted,) = hits_of(doc)
    assert dotted["id"] == hit["id"] and dotted["kind"] == "code"

    code, _, doc = call(["search", job, "torch-nn-Linear"], capsys)
    assert code == 0 and not hits_of(doc)
    assert str(doc["message"]).startswith("0 matches for torch-nn-Linear")

    code, _, doc = call(["search", job, "max seq length"], capsys)  # a phrase: spaces, no `_`
    assert code == 0
    assert {h["kind"] for h in hits_of(doc)} == {"text"}  # only the paragraph


def test_running_head_is_counted_not_listed(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    heads = [b for b in open_job(job).blocks() if b["furniture"] and RUNNING_HEAD in b["text"]]
    assert len(heads) >= 3  # the running head was recognised on several pages
    code, _, doc = call(["search", job, "invented", "handbook"], capsys)
    assert code == 0
    assert not hits_of(doc)
    assert doc["hidden_furniture"] == len(heads)
    assert doc["matches"] == {
        "text": 0,
        "heading": 0,
        "code": 0,
        "table": 0,
        "caption": 0,
        "footnote": 0,
        "reference": 0,
    }

    code, _, doc = call(["search", job, "Handbook", "Title"], capsys)  # the one printed heading
    assert code == 0
    (title,) = hits_of(doc)
    assert title["kind"] == "heading" and title["page"] == 1 and "hidden_furniture" not in doc


def test_label_and_section_fields_of_a_hit(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    code, _, doc = call(["search", job, "Body line 0 of physical page 6"], capsys)
    assert code == 0
    (hit,) = hits_of(doc)
    assert (hit["page"], hit["label"], hit["section"]) == (6, "4", "s3")
    assert list(hit) == ["id", "kind", "page", "label", "section", "bbox", "cell", "snippet"]
    stored = _block_of(job, hit["id"])
    assert [float(v) for v in str(hit["bbox"]).split(",")] == pytest.approx(stored["bbox"])

    code, _, doc = call(["search", job, "Handbook", "Title"], capsys)
    assert code == 0
    (title,) = hits_of(doc)
    assert (title["page"], title["label"], title["section"]) == (1, "i", "")  # before any section


def test_section_filter_includes_the_subsection(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    code, _, toc = call(["toc", job], capsys)
    assert code == 0
    ids = {str(row["title"]): str(row["id"]) for row in toc["sections"]}
    chapter, sub = ids["Chapter 1 Foundations"], ids["1.1 Tokens"]
    assert [r["level"] for r in toc["sections"]] == [1, 2, 1]

    code, _, everywhere = call(["search", job, "Body line 5", "--sort", "page"], capsys)
    assert code == 0
    assert [h["page"] for h in hits_of(everywhere)] == [1, 2, 3, 4, 5, 6, 7, 8]

    code, _, inside = call(["search", job, "Body line 5", "--section", chapter], capsys)
    assert code == 0
    assert sorted(h["page"] for h in hits_of(inside)) == [2, 3, 4]
    assert {h["section"] for h in hits_of(inside)} <= {chapter, sub}
    assert {h["section"] for h in hits_of(inside)} == {chapter, sub}

    code, _, only_sub = call(["search", job, "Body line 5", "--section", sub], capsys)
    assert code == 0
    assert sorted(h["page"] for h in hits_of(only_sub)) == [3, 4]
    assert {h["section"] for h in hits_of(only_sub)} == {sub}

    code, _, _ = call(["search", job, "Body", "--section", "s999"], capsys)
    assert code == 1


def test_help_lines_run_as_commands_and_succeed(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    statement = index(statement_pdf(tmp_path / "statement.pdf"), capsys)
    queries = [
        ["search", job, "Body line 0"],  # a page of hits: a continuation line
        ["search", job, "Body line 0", "--limit", "2"],
        ["search", job, "max_seq_length"],
        ["search", job, "zzzqqx"],  # empty result: the toc help line
        ["search", job, "line Body"],  # phrase that only matches as words
        ["search", statement, "bunga"],  # a table row: the table help line
        ["search", statement, "--limit", "1", "--", "-225.000,00"],
    ]
    seen: set[str] = set()
    for argv in queries:
        code, _, doc = call(argv, capsys)
        assert code == 0
        for follow in commands_in(doc["help"]):
            seen.add(follow[0])
            code, out, _ = call([*follow], capsys)
            assert code == 0, f"{follow} failed: {out}"
    assert {"search", "page", "section", "table", "toc"} <= seen


def test_phrase_that_only_matches_as_words_has_a_help_line(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    code, _, doc = call(["search", job, "limit below"], capsys)
    assert code == 0 and not hits_of(doc)
    assert any(f"search {job} limit below" in str(line) for line in doc["help"])
    code, _, again = call(["search", job, "limit", "below"], capsys)
    assert code == 0 and len(hits_of(again)) == 1


def test_search_and_export_after_the_pdf_is_deleted(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = book_pdf(tmp_path / "book.pdf")
    job = index(pdf, capsys)
    queries = [
        ["search", job, "tokenization"],
        ["search", job, "max_seq_length", "--kind", "code"],
        ["search", job, "Body line 5", "--sort", "page", "--limit", "3"],
        ["search", job, "zzzqqx"],
    ]
    before = [call(argv, capsys) for argv in queries]
    assert [code for code, _, _ in before] == [0, 0, 0, 0]
    code, _, _ = call(["export", job, "--out", str(tmp_path / "pack-before")], capsys)
    assert code == 0
    pdf.unlink()
    assert [call(argv, capsys) for argv in queries] == before
    code, _, doc = call(["export", job, "--out", str(tmp_path / "pack-after")], capsys)
    assert code == 0 and doc["status"] == "written"
    assert snapshot_contents(tmp_path / "pack-after") == snapshot_contents(tmp_path / "pack-before")


def snapshot_contents(root: Path) -> dict[str, bytes]:
    """Relative path to bytes of every file under `root`."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_search_writes_nothing(
    home: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    statement = index(statement_pdf(tmp_path / "statement.pdf"), capsys)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    before = snapshot(tmp_path)
    for argv in (
        ["search", job, "tokenization"],
        ["search", job, "zzzqqx"],
        ["search", job, "Body", "--limit", "1", "--offset", "1"],
        ["search", statement, "bunga", "104.166,67"],
    ):
        code, _, _ = call(argv, capsys)
        assert code == 0
    assert snapshot(tmp_path) == before
    assert not any(work.iterdir())


# ---- The statement ----------------------------------------------------------------------------


def _cell(doc: dict[str, Any], row: int, col: int) -> dict[str, Any]:
    (cell,) = [c for c in doc["cells"] if (c["row"], c["col"]) == (row, col)]
    return cell


def test_statement_row_is_a_hit_with_its_cell_and_box(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(statement_pdf(tmp_path / "statement.pdf"), capsys)
    code, _, doc = call(["search", job, "bunga", "104.166,67"], capsys)
    assert code == 0
    (hit,) = hits_of(doc)
    assert (hit["kind"], hit["page"], hit["cell"]) == ("table", 2, "r4c2")
    assert doc["matches"] == {
        "text": 0,
        "heading": 0,
        "code": 0,
        "table": 1,
        "caption": 0,
        "footnote": 0,
        "reference": 0,
    }
    assert "Bunga deposito" in str(hit["snippet"]) and "104.166,67" in str(hit["snippet"])

    code, _, table = call(["table", job, str(hit["id"])], capsys)
    assert code == 0
    cell = _cell(table, 4, 2)
    assert cell["text"] == "Bunga deposito"
    assert [float(v) for v in str(hit["bbox"]).split(",")] == pytest.approx(
        [float(v) for v in str(cell["bbox"]).split(",")]
    )
    assert any(f"table {job} {hit['id']}" in str(line) for line in doc["help"])


def test_statement_terms_in_different_rows_give_no_hit(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(statement_pdf(tmp_path / "statement.pdf"), capsys)
    code, _, doc = call(["search", job, "bunga", "Penjualan"], capsys)  # rows 4 and 6
    assert code == 0 and not hits_of(doc)


def test_statement_number_with_separators_and_leading_dash(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(statement_pdf(tmp_path / "statement.pdf"), capsys)
    code, _, doc = call(["search", job, "--", "-225.000,00"], capsys)
    assert code == 0
    (hit,) = hits_of(doc)
    assert (hit["kind"], hit["page"]) == ("table", 1)
    code, _, table = call(["table", job, str(hit["id"])], capsys)
    assert code == 0
    row, col = (int(n) for n in re.fullmatch(r"r(\d+)c(\d+)", str(hit["cell"])).groups())  # type: ignore[union-attr]
    assert _cell(table, row, col)["text"] == "-225.000,00"

    code, _, plain = call(["search", job, "225.000,00"], capsys)  # same row, also inside the dash
    assert code == 0 and [h["cell"] for h in hits_of(plain)] == [hit["cell"]]

    code, _, comma = call(["search", job, "1,250.00"], capsys)  # other separators do not match
    assert code == 0 and not hits_of(comma)


def test_statement_several_rows_of_one_table(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(statement_pdf(tmp_path / "statement.pdf"), capsys)
    code, _, doc = call(["search", job, "0,00", "--exact", "--kind", "table"], capsys)
    assert code == 0
    zero_rows = [i for i, row in enumerate(STATEMENT_TRANSACTIONS) if "0,00" in row]
    hits = hits_of(doc)
    assert len(hits) == len(zero_rows) == 5
    assert len({h["id"] for h in hits}) == 1
    assert len({h["cell"] for h in hits}) == len(hits)
    assert doc["matches"]["table"] == len(hits)
    code, _, ordered = call(["search", job, "0,00", "--exact", "--sort", "page"], capsys)
    assert code == 0
    rows = [int(str(h["cell"]).split("c")[0][1:]) for h in hits_of(ordered)]
    assert rows == sorted(rows)
