"""End to end: a synthetic book through index, toc, page and section; then without the PDF."""

import time
from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi.store import open_job
from helpers import Text, make_pdf, run_cli

PAGES = 14
TOC = [
    (1, "Preface", 2),
    (1, "Chapter 1 Basics", 3),
    (2, "1.1 Setup", 4),
    (1, "Chapter 2 Functions", 6),
]
LABELS: list[dict[str, Any]] = [
    {"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1},
    {"startpage": 2, "prefix": "", "style": "D", "firstpagenum": 1},
]
HEADINGS = {
    1: ("Title Page", 24),
    2: ("Preface", 18),
    3: ("Chapter 1 Basics", 18),
    4: ("1.1 Setup", 14),
    6: ("Chapter 2 Functions", 18),
}
CODE = ["def greet(name):", "    return name", "        pass"]


def _book(path: Path) -> Path:
    pages: list[list[Text]] = []
    for n in range(1, PAGES + 1):
        runs = [Text(72, 40, "The Test Book", size=8), Text(200, 620, f"Page {n}", size=8)]
        if n in HEADINGS:
            title, size = HEADINGS[n]
            runs.append(Text(72, 100, title, font="hebo", size=size))
        for i in range(8):
            line = f"Body line {i} of physical page {n} talks about topic {n}."
            runs.append(Text(72, 140 + 14 * i, line))
        if n == 7:  # no spaces in the text layer: indentation comes from the x positions
            runs += [
                Text(72, 300, "def greet(name):", font="cour"),
                Text(96, 312, "return name", font="cour"),
                Text(120, 324, "pass", font="cour"),
            ]
        pages.append(runs)
    return make_pdf(path, pages, toc=TOC, labels=LABELS)


def _lookups(job: str, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    """Run toc, page --label and a followed section; return what the assertions need."""
    code, toc = run_cli(["toc", job], capsys)
    assert code == 0
    assert toc["toc_source"] == "bookmarks"
    titles = [row["title"] for row in toc["sections"]]
    assert titles == ["Preface", "Chapter 1 Basics", "1.1 Setup", "Chapter 2 Functions"]
    labels = {row["title"]: row["label"] for row in toc["sections"]}
    assert labels["Chapter 1 Basics"] == "1"

    code, page = run_cli(["page", job, "--label", "1"], capsys)
    assert code == 0
    assert page["page"] == 3
    assert page["label"] == "1"
    text = "\n".join(str(b["text"]) for b in page["blocks"])
    assert "Chapter 1 Basics" in text
    assert "Body line 0 of physical page 3" in text
    assert "The Test Book" not in text  # running header hidden
    assert "Page 3" not in text  # page number hidden
    assert page["hidden_furniture"] == 2

    code, listing = run_cli(["page", job, "--page", "7"], capsys)
    assert code == 0
    code_blocks = [b for b in listing["blocks"] if b["kind"] == "code"]
    assert [b["text"] for b in code_blocks] == ["\n".join(CODE)]
    assert listing["rebuilt_whitespace"] == [code_blocks[0]["id"]]

    sections = {row["title"]: row["id"] for row in toc["sections"]}
    code, first = run_cli(
        ["section", job, sections["Chapter 1 Basics"], "--max-tokens", "500"], capsys
    )
    assert code == 0
    joined = [str(b["text"]) for b in first["blocks"]]
    cursors = 1
    doc = first
    while doc.get("next"):
        code, doc = run_cli(
            [
                "section",
                job,
                sections["Chapter 1 Basics"],
                "--cursor",
                doc["next"],
                "--max-tokens",
                "500",
            ],
            capsys,
        )
        assert code == 0
        joined += [str(b["text"]) for b in doc["blocks"]]
        cursors += 1
        assert cursors < 100
    return {"cursors": cursors, "text": "\n".join(joined)}


def test_book_end_to_end(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pdf = _book(tmp_path / "book.pdf")
    started = time.perf_counter()
    code, summary = run_cli(["index", str(pdf)], capsys)
    elapsed = time.perf_counter() - started
    capsys.readouterr()
    assert code == 0
    assert summary["pages"] == PAGES
    assert summary["pages_without_text"] == 0
    assert summary["code_blocks"] == 1
    assert summary["sections"] == 4
    assert summary["toc_source"] == "bookmarks"
    assert summary["reused"] is False
    assert elapsed < 30
    job = summary["job"]

    with_pdf = _lookups(job, capsys)
    assert with_pdf["cursors"] > 1  # the section really needed its cursors
    assert "Body line 0 of physical page 4" in with_pdf["text"]  # 1.1 Setup is inside Chapter 1
    assert "physical page 6" not in with_pdf["text"]  # Chapter 2 starts a new section

    pdf.unlink()
    without_pdf = _lookups(job, capsys)
    assert without_pdf == with_pdf

    assert [s["id"] for s in open_job(job).sections()] == ["s1", "s2", "s3", "s4"]
