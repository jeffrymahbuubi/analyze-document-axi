"""An EPUB through every command: one EPUB 3 book and one EPUB 2 book, then the same lookups
after the EPUB file is deleted. Invented books only."""

from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi import cli
from analyze_document_axi.contracts import DEFAULT_MAX_TOKENS, Block, est_tokens
from analyze_document_axi.store import open_job
from epub_helpers import make_epub
from helpers import run_cli

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(200))
EMAIL = "jane.sample@example.com"

NAV3 = (
    '<nav epub:type="toc"><ol>'
    '<li><a href="ch1.xhtml">Chapter One</a>'
    '<ol><li><a href="ch1.xhtml#code">Code</a></li></ol></li>'
    '<li><a href="ch2.xhtml">Chapter Two</a></li></ol></nav>'
    '<nav epub:type="page-list" hidden=""><ol>'
    '<li><a href="ch1.xhtml#p11">11</a></li><li><a href="ch1.xhtml#p12">12</a></li></ol></nav>'
)
CH1 = (
    '<h1 id="c1">Chapter One</h1>'
    '<p id="p11">Intro with a note<a epub:type="noteref" href="#n1">1</a> and the term unicorn.</p>'
    '<section id="code"><h2>Code</h2><pre id="p12">def f(x):\n    return x + 1</pre></section>'
    '<p hidden="">Hidden text</p>'
    "<table><caption>Table 1-1. Tools</caption>"
    '<thead><tr><th>Tool</th><th colspan="2">Strength</th></tr></thead><tbody>'
    "<tr><td>Alpha</td><td>fast</td><td>big</td></tr>"
    '<tr><td rowspan="2">Beta</td><td>slow</td><td>small</td></tr>'
    "<tr><td>mid</td><td>tiny</td></tr></tbody></table>"
    '<figure><img src="images/a.png" alt=""/><figcaption>Figure 1-1. A cover</figcaption></figure>'
    '<aside epub:type="footnote" id="n1"><p>A note.</p></aside>'
)
CH2 = f"<h1>Chapter Two</h1><p>Mail me at {EMAIL} about the unicorn.</p>"

NCX2 = (
    '<navMap><navPoint id="n1" playOrder="1"><navLabel><text>Alpha</text></navLabel>'
    '<content src="a.xhtml"/>'
    '<navPoint id="n2" playOrder="2"><navLabel><text>Alpha part</text></navLabel>'
    '<content src="a.xhtml#part"/></navPoint></navPoint>'
    '<navPoint id="n3" playOrder="3"><navLabel><text>Beta</text></navLabel>'
    '<content src="b.xhtml"/></navPoint></navMap>'
    '<pageList><pageTarget id="t5" type="normal" value="5"><navLabel><text>5</text></navLabel>'
    '<content src="a.xhtml#pg5"/></pageTarget></pageList>'
)
A2 = (
    '<h1>Alpha</h1><p id="pg5">Printed five.</p><h2 id="part">Part</h2>'
    "<p>Second text with the unicorn.</p>"
)
B2 = '<h1>Beta</h1><p>Final text.</p><figure><img src="img/b.png"/></figure>'


def book3(tmp_path: Path) -> Path:
    return make_epub(
        tmp_path / "three.epub",
        {"ch1.xhtml": CH1, "ch2.xhtml": CH2},
        nav=NAV3,
        files={"OEBPS/images/a.png": PNG},
    )


def book2(tmp_path: Path) -> Path:
    return make_epub(
        tmp_path / "two.epub",
        {"a.xhtml": A2, "b.xhtml": B2},
        version="2.0",
        ncx=NCX2,
        files={"OEBPS/img/b.png": PNG[::-1]},
    )


def ask(argv: list[str], capsys: pytest.CaptureFixture[str]) -> Any:
    """The decoded output of one command that exits 0."""
    code, doc = run_cli(argv, capsys)
    assert code == 0, (argv, doc)
    return doc


def raw(argv: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    assert cli.run(argv) == 0, argv
    out = capsys.readouterr().out
    limit = next(
        (int(argv[i + 1]) for i, a in enumerate(argv) if a == "--max-tokens"), DEFAULT_MAX_TOKENS
    )
    assert est_tokens(out) <= limit, (argv, est_tokens(out))
    return out


def first(job: str, kind: str) -> Block:
    return next(b for b in open_job(job).blocks() if b["kind"] == kind)


def lookups(job: str) -> list[list[str]]:
    """The lookups that need only the job store."""
    kinds = {b["kind"] for b in open_job(job).blocks()}
    tables = [["table", job, first(job, "table")["id"]]] if "table" in kinds else []
    figure = first(job, "figure")["id"]
    return [
        ["toc", job],
        ["toc", job, "--fields", "parent,anchor,blocks"],
        ["page", job, "--page", "1"],
        ["page", job, "--page", "2"],
        ["section", job, "s1"],
        ["table", job],
        *tables,
        ["figure", job],
        ["figure", job, figure],
        ["search", job, "unicorn"],
    ]


@pytest.fixture
def job3(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> str:
    code, doc = run_cli(["index", str(book3(tmp_path))], capsys)
    assert code == 0
    assert (doc["format"], doc["pages"], doc["toc_source"]) == ("epub", 2, "nav")
    return str(doc["job"])


@pytest.fixture
def job2(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> str:
    code, doc = run_cli(["index", str(book2(tmp_path))], capsys)
    assert code == 0
    assert (doc["format"], doc["pages"], doc["toc_source"]) == ("epub", 2, "ncx")
    return str(doc["job"])


def test_the_epub_3_book_through_every_command(
    job3: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for argv in lookups(job3):
        raw(argv, capsys)
    toc = ask(["toc", job3], capsys)
    assert [(s["title"], s["label"]) for s in toc["sections"]] == [
        ("Chapter One", None),
        ("Code", "11"),
        ("Chapter Two", "12"),
    ]
    found = ask(["search", job3, "unicorn"], capsys)
    assert found["count"] == "2 of 2 total"
    assert {h["page"] for h in found["hits"]} == {1, 2}
    table = ask(["table", job3, first(job3, "table")["id"]], capsys)
    assert table["size"] == "4x3"
    assert table["label"] == "12"
    assert [c["span"] for c in table["cells"]][:2] == [1, 2]
    assert not any("bbox" in c for c in table["cells"])
    page = ask(["page", job3, "--page", "1"], capsys)
    texts = [r["text"] for r in page["blocks"]]
    assert "def f(x):\n    return x + 1" in texts
    assert "A note." in texts
    assert not any("Hidden" in t for t in texts)
    image = ask(["figure", job3, first(job3, "figure")["id"], "--image"], capsys)
    assert Path(image["image"]).read_bytes() == PNG
    pack = tmp_path / "pack"
    raw(["export", job3, "--out", str(pack)], capsys)
    text = (pack / "parts" / "001.md").read_text(encoding="utf-8")
    assert "<!-- printed page 11 -->" in text
    assert "<!-- printed page 12 -->" in text
    red = ask(["redact", job3], capsys)
    target = str(red["redacted_job"])
    assert red["entities"] == 1
    for argv in lookups(target):
        raw(argv, capsys)
    raw(["export", target, "--out", str(tmp_path / "redacted-pack")], capsys)
    redacted = (tmp_path / "redacted-pack" / "parts" / "001.md").read_text(encoding="utf-8")
    assert EMAIL not in redacted
    assert "<EMAIL_1>" in redacted


def test_the_epub_2_book_through_every_command(
    job2: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for argv in lookups(job2):
        raw(argv, capsys)
    toc = ask(["toc", job2], capsys)
    assert [(s["level"], s["title"]) for s in toc["sections"]] == [
        (1, "Alpha"),
        (2, "Alpha part"),
        (1, "Beta"),
    ]
    assert toc["toc_source"] == "ncx"
    page = ask(["page", job2, "--label", "5"], capsys)
    assert page["blocks"][0]["text"] == "Printed five."
    assert page["label"] == "5"
    figures = ask(["figure", job2], capsys)
    assert figures["figures"][0]["file"] == "OEBPS/img/b.png"
    assert figures["figures"][0]["name"] == ""
    one = ask(["figure", job2, figures["figures"][0]["id"]], capsys)
    assert one["message"] == "this figure has no caption"
    image = ask(["figure", job2, figures["figures"][0]["id"], "--image"], capsys)
    assert Path(image["image"]).read_bytes() == PNG[::-1]
    raw(["export", job2, "--out", str(tmp_path / "pack")], capsys)
    target = str(ask(["redact", job2], capsys)["redacted_job"])
    raw(["page", target, "--page", "1"], capsys)


@pytest.mark.parametrize("which", ["three", "two"])
def test_the_same_lookups_after_the_epub_file_is_deleted(
    which: str, home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = book3(tmp_path) if which == "three" else book2(tmp_path)
    code, doc = run_cli(["index", str(path)], capsys)
    assert code == 0
    job = str(doc["job"])
    argvs = [*lookups(job), ["page", job, "--label", "5" if which == "two" else "11"]]
    before = [raw(argv, capsys) for argv in argvs]
    pack = tmp_path / "pack"
    raw(["export", job, "--out", str(pack)], capsys)
    path.unlink()
    assert [raw(argv, capsys) for argv in argvs] == before
    code, again = run_cli(["export", job, "--out", str(pack)], capsys)
    assert (code, again["status"]) == (0, "already up to date")
    assert run_cli(["redact", job], capsys)[0] == 0
    figure = first(job, "figure")["id"]
    code, error = run_cli(["figure", job, figure, "--image"], capsys)
    assert code == 1
    assert str(path) in error["error"]
