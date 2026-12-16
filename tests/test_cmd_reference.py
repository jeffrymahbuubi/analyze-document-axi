"""`reference`: the list, the lookup by citation, the empty states and the store (invented data)."""

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import (
    EXTRACT_SCHEMA,
    Block,
    PageRecord,
    ReferenceStart,
    est_tokens,
    read_json,
    write_json,
)
from analyze_document_axi.store import open_job
from helpers import Text, make_block, make_job, make_pdf, make_reference_block

JOB = "0123456789abcdef"
BIN = "analyze-document-axi"


@pytest.fixture(autouse=True)
def _register(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    """The lead registers `reference` in `commands/__init__.py` later; tests do it themselves."""
    monkeypatch.setitem(COMMANDS, "reference", "analyze_document_axi.commands.reference")


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, Any]:
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip()) if out.strip() else {}


def _start(line: int, entry: int, label: str | None = None) -> ReferenceStart:
    return {"line": line, "entry": entry, "label": label}


def _pages(count: int) -> list[PageRecord]:
    return [
        {"page": n, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 0}
        for n in range(1, count + 1)
    ]


def _job(home: Path, blocks: list[Block], pages: int = 12) -> None:
    records = _pages(pages)
    for record in records:
        record["blocks"] = sum(1 for b in blocks if b["page"] == record["page"])
    make_job(home, pages=records, blocks=blocks)


def _entry_text(n: int, label: bool) -> str:
    head = f"[{n}] " if label else ""
    return f"{head}Author{n} Example. 20{10 + n % 10}. A made-up title number {n}."


def _list(count: int, *, labels: bool = False, per_page: int = 10) -> list[Block]:
    """`count` entries, one block each, `per_page` to a page from page 3 on."""
    return [
        make_reference_block(
            3 + i // per_page,
            i % per_page,
            _entry_text(i + 1, labels),
            entry=i + 1,
            starts=[_start(0, i + 1, str(i + 1) if labels else None)],
        )
        for i in range(count)
    ]


LEWIS = "Mike Lewis, Yinhan Liu, Naman Goyal. 2019. A made-up model for text. Preprint."
YANG_A = "Yang Liu and Mirella Lapata. 2019. A made-up summary method."
YANG_B = "Zhilin Yang, Zihang Dai. 2019. A made-up network."


def _cited(home: Path) -> None:
    texts = (LEWIS, YANG_A, YANG_B, "Jacob Devlin, Ming-Wei Chang. 2019. A made-up encoder.")
    _job(
        home,
        [
            make_reference_block(5, i, text, entry=i + 1, starts=[_start(0, i + 1)])
            for i, text in enumerate(texts)
        ],
    )


# --- the list -------------------------------------------------------------------------------------


def test_list_of_35_entries(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _list(35)
    _job(home, blocks)
    code, _, doc = _run(["reference", JOB], capsys)
    assert code == 0
    assert list(doc) == ["job", "file", "count", "entries", "help"]
    assert (doc["job"], doc["file"]) == (JOB, "book.pdf")
    assert doc["count"] == "35 of 35 total"
    rows = doc["entries"]
    assert [r["n"] for r in rows] == list(range(1, 36))
    assert list(rows[0]) == ["n", "label", "page", "id", "text"]
    assert rows[0] == {
        "n": 1,
        "label": "",
        "page": 3,
        "id": blocks[0]["id"],
        "text": "Author1 Example. 2011. A made-up title number 1.",
    }
    assert (rows[34]["page"], rows[34]["id"]) == (6, blocks[34]["id"])
    assert any(line.startswith(f'Run `{BIN} reference {JOB} "[12]"`') for line in doc["help"])


def test_labelled_entries_show_their_label(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _list(3, labels=True))
    _, _, doc = _run(["reference", JOB], capsys)
    assert [r["label"] for r in doc["entries"]] == ["1", "2", "3"]
    assert doc["entries"][1]["text"].startswith("[2] Author2")


def test_entry_in_two_blocks(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    one = make_reference_block(3, 0, "Anna Example. 2020.", entry=3, starts=[_start(0, 3)])
    two = make_reference_block(
        3, 1, "A made-up title\nof four\nshort\nlines.", entry=3, bbox=(72, 120, 290, 170)
    )
    _job(home, [one, two])
    _, _, doc = _run(["reference", JOB], capsys)
    assert doc["count"] == "1 of 1 total"
    assert doc["entries"] == [
        {
            "n": 3,
            "label": "",
            "page": 3,
            "id": one["id"],
            "text": "Anna Example. 2020. A made-up title of four short lines.",
        }
    ]


def test_two_entries_in_one_block(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    block = make_reference_block(
        4,
        0,
        "[10] Anna Example. 2020.\nA first title.\n[11] Bodo Sample. 2021.\nA second title.",
        entry=10,
        starts=[_start(0, 10, "10"), _start(2, 11, "11")],
    )
    _job(home, [block])
    _, _, doc = _run(["reference", JOB], capsys)
    first, second = doc["entries"]
    assert (first["n"], first["id"], second["n"], second["id"]) == (
        10,
        block["id"],
        11,
        block["id"],
    )
    assert first["text"] == "[10] Anna Example. 2020. A first title."
    assert second["text"] == "[11] Bodo Sample. 2021. A second title."


def test_paged_list(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _list(54))
    code, _, doc = _run(["reference", JOB, "--limit", "10"], capsys)
    assert code == 0
    assert doc["count"] == "10 of 54 total"
    assert any(f"{BIN} reference {JOB} --limit 10 --offset 10" in line for line in doc["help"])
    _, _, later = _run(["reference", JOB, "--limit", "10", "--offset", "50"], capsys)
    assert [r["n"] for r in later["entries"]] == [51, 52, 53, 54]


def test_the_budget_cuts_the_list_and_shows_the_count(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, _list(300, per_page=30), pages=20)
    code, out, doc = _run(["reference", JOB, "--max-tokens", "500"], capsys)
    assert code == 0
    assert est_tokens(out) <= 500
    assert doc["count"].endswith("of 300 total")
    assert len(doc["entries"]) < 300


def test_offset_past_the_end_says_so(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _list(35))
    code, _, doc = _run(["reference", JOB, "--offset", "50"], capsys)
    assert code == 0
    assert doc["message"] == "0 reference entries from offset 50 (35 in total)"
    assert "entries" not in doc
    assert f"Run `{BIN} reference {JOB}` to start from the first entry" in doc["help"]


def test_bad_limit_and_offset_are_usage_errors(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, _list(3))
    assert _run(["reference", JOB, "--limit", "0"], capsys)[0] == 2
    assert _run(["reference", JOB, "--offset", "-1"], capsys)[0] == 2


def test_help_lists_flags_and_two_examples(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, doc = _run(["reference", "--help"], capsys)
    assert code == 0
    assert doc["command"] == "reference"
    flags = [f["flag"] for f in doc["flags"]]
    assert "citation" in flags
    assert any(f.startswith("--limit") for f in flags)
    assert any(f.startswith("--offset") for f in flags)
    assert len(doc["examples"]) >= 2


# --- the lookup -----------------------------------------------------------------------------------


def test_number_in_brackets(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _list(20, labels=True))
    code, _, doc = _run(["reference", JOB, "[12]"], capsys)
    assert code == 0
    assert list(doc) == ["job", "file", "query", "by", "count", "entries", "help"]
    assert (doc["query"], doc["by"], doc["count"]) == ("[12]", "label", "1 of 1 total")
    [row] = doc["entries"]
    assert row["n"] == 12 and row["text"].startswith("[12] ")


def test_a_bare_number_is_a_label_too(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _list(20, labels=True))
    _, _, doc = _run(["reference", JOB, "7"], capsys)
    assert (doc["by"], [r["n"] for r in doc["entries"]]) == ("label", [7])


def test_author_and_year_in_parentheses(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _cited(home)
    code, _, doc = _run(["reference", JOB, "(Lewis et al., 2019)"], capsys)
    assert code == 0
    assert (doc["query"], doc["by"]) == ("(Lewis et al., 2019)", "author-year")
    assert [r["text"] for r in doc["entries"]] == [LEWIS]
    assert doc["entries"][0]["n"] == 1


def test_words_without_quotes_are_joined_into_the_query(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _cited(home)
    _, _, doc = _run(["reference", JOB, "Devlin", "2019"], capsys)
    assert doc["query"] == "Devlin 2019"
    assert [r["n"] for r in doc["entries"]] == [4]


def test_the_surname_wins_over_the_given_name(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _cited(home)
    _, _, doc = _run(["reference", JOB, "Yang et al. 2019"], capsys)
    assert [r["n"] for r in doc["entries"]] == [3]


def test_two_entries_fit(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _cited(home)
    _, _, doc = _run(["reference", JOB, "Liu 2019"], capsys)
    assert doc["count"] == "1 of 1 total"  # Lewis's coauthor Liu is not the first author
    assert [r["n"] for r in doc["entries"]] == [2]
    _job(
        home,
        [
            make_reference_block(
                5, 0, "Yinhan Liu, A. B. 2019. One.", entry=1, starts=[_start(0, 1)]
            ),
            make_reference_block(
                5, 1, "Zhuang Liu, C. D. 2019. Two.", entry=2, starts=[_start(0, 2)]
            ),
        ],
    )
    _, _, both = _run(["reference", JOB, "Liu et al. 2019"], capsys)
    assert both["count"] == "2 of 2 total"
    assert [r["n"] for r in both["entries"]] == [1, 2]


def test_lookup_pages_like_the_list(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _list(30))
    _, _, doc = _run(["reference", JOB, "Example", "--limit", "5"], capsys)
    assert doc["count"] == "5 of 30 total"
    assert any("--offset 5" in line for line in doc["help"])
    _, _, past = _run(["reference", JOB, "Example", "--offset", "40"], capsys)
    assert past["message"] == "0 reference entries from offset 40 (30 in total)"


def test_citation_without_label_or_name_is_a_usage_error(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, _list(3))
    code, _, doc = _run(["reference", JOB, "see below"], capsys)
    assert code == 2
    assert doc["error"] == "cannot read a citation from 'see below'"
    assert doc["help"] == [
        "Give a label such as `[12]` or an author with a year such as `(Author, 2020)`"
    ]


def test_a_bad_citation_is_an_error_even_without_a_list(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, [make_block(1, 0, "Only words")])
    code, _, doc = _run(["reference", JOB, "see below"], capsys)
    assert code == 2 and "cannot read a citation" in doc["error"]


# --- empty states ---------------------------------------------------------------------------------


def test_book_without_a_reference_list(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, [make_block(1, 0, "Only words")])
    code, _, doc = _run(["reference", JOB], capsys)
    assert code == 0
    assert doc["message"] == (
        "0 reference entries found (no reference list was recognised in this document)"
    )
    assert "entries" not in doc and "count" not in doc
    assert not any("--force" in line for line in doc["help"])
    assert not any("PDF files only" in line for line in doc["help"])


def test_lookup_on_a_book_without_a_list_gives_the_same_message(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, [make_block(1, 0, "Only words")])
    code, _, doc = _run(["reference", JOB, "Lewis 2019"], capsys)
    assert code == 0
    assert doc["message"].startswith("0 reference entries found")
    assert (doc["query"], doc["by"]) == ("Lewis 2019", "author-year")


def test_citation_not_in_the_list(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _list(35))
    code, _, doc = _run(["reference", JOB, "Knuth 1984"], capsys)
    assert code == 0
    assert doc["message"] == "0 of 35 reference entries match Knuth 1984"
    assert "entries" not in doc
    assert any(f"{BIN} reference {JOB}`" in line for line in doc["help"])
    assert any(f"{BIN} search {JOB} Knuth`" in line for line in doc["help"])


def test_label_not_in_a_labelled_list_searches_for_the_label(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, _list(5, labels=True))
    _, _, doc = _run(["reference", JOB, "[99]"], capsys)
    assert doc["message"] == "0 of 5 reference entries match [99]"
    assert any(f"{BIN} search {JOB} 99`" in line for line in doc["help"])


def test_number_on_a_list_without_labels(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _list(20))
    code, _, doc = _run(["reference", JOB, "12"], capsys)
    assert code == 0
    assert doc["message"] == (
        "0 of 20 reference entries match 12 (the entries of this document have no labels)"
    )
    assert doc["by"] == "label"


def test_epub_job(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    job = make_job(home, pages=_pages(1), blocks=[make_block(1, 0, "Only words")])
    manifest = read_json(job.path("manifest"))
    manifest["format"] = "epub"
    write_json(job.path("manifest"), manifest)
    code, _, doc = _run(["reference", JOB], capsys)
    assert code == 0
    assert doc["message"].startswith("0 reference entries found")
    assert "Reference lists are recognised in PDF files only" in doc["help"]
    assert not any("--force" in line for line in doc["help"])


def test_job_of_an_older_schema_suggests_indexing_again(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = make_job(home, pages=_pages(1), blocks=[make_block(1, 0, "Only words")])
    manifest = read_json(job.path("manifest"))
    manifest["extract_schema"] = EXTRACT_SCHEMA - 1
    write_json(job.path("manifest"), manifest)
    code, _, doc = _run(["reference", JOB], capsys)
    assert code == 0
    assert any(f"{BIN} index <pdf> --force" in line for line in doc["help"])
    assert not any("PDF files only" in line for line in doc["help"])


def test_unknown_job(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, _, doc = _run(["reference", "ffff0000"], capsys)
    assert code == 1 and "no job id starts with" in doc["error"]


# --- the store only -------------------------------------------------------------------------------


def _labelled_pdf(path: Path) -> Path:
    runs = [Text(72, 100, "References", font="hebo", size=14)]
    for i, name in enumerate(("Anna Example", "Bodo Sample", "Cora Invented"), start=1):
        runs.append(Text(72, 120 + 40 * i, f"[{i}] {name}. 2020. A made-up title that runs"))
        runs.append(Text(84, 132 + 40 * i, "over to a second line."))
    return make_pdf(path, [runs])


def test_works_after_the_pdf_is_deleted(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _labelled_pdf(tmp_path / "refs.pdf")
    _, _, indexed = _run(["index", str(pdf)], capsys)
    job = indexed["job"]
    assert indexed["reference_entries"] == 3
    before = [_run(["reference", job, *rest], capsys)[1] for rest in ([], ["[3]"], ["Sample 2020"])]
    assert "Cora Invented" in before[1]
    pdf.unlink()
    after = [_run(["reference", job, *rest], capsys)[1] for rest in ([], ["[3]"], ["Sample 2020"])]
    assert after == before
    _, _, three = _run(["reference", job], capsys)
    assert [r["label"] for r in three["entries"]] == ["1", "2", "3"]


def test_redacted_job_lists_the_redacted_text(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    email = "anna.example@example.com"
    block = make_reference_block(
        3,
        0,
        f"[1] Example, A. 2020. A made-up title. Contact {email}.",
        entry=1,
        starts=[_start(0, 1, "1")],
    )
    _job(home, [block])
    code, _, red = _run(["redact", JOB], capsys)
    assert code == 0
    code, out, doc = _run(["reference", red["redacted_job"]], capsys)
    assert code == 0
    assert doc["count"] == "1 of 1 total"
    assert email not in out
    assert doc["entries"][0]["text"].startswith("[1] Example, A. 2020.")
    stored = open_job(red["redacted_job"]).blocks()[0]
    assert doc["entries"][0]["text"] == " ".join(stored["text"].split())
    assert stored["kind"] == "reference"


def test_the_module_imports_neither_the_pdf_library_nor_the_pdf_package() -> None:
    code = (
        "import sys, argparse\n"
        "import analyze_document_axi.commands.reference as m\n"
        "m.configure(argparse.ArgumentParser())\n"
        "bad = [n for n in sys.modules if n == 'pymupdf' or n.startswith('pymupdf.')"
        " or n == 'analyze_document_axi.pdf' or n.startswith('analyze_document_axi.pdf.')]\n"
        "print(','.join(bad))\n"
    )
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert done.stdout.strip() == ""
