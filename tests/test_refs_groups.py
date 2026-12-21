"""Group citations such as `[13], [14]` and `[28]-[30]` (design rule Q7), on invented data only."""

from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import Block, CliError, PageRecord, ReferenceStart
from analyze_document_axi.refs import BY_LABEL, Entry, entries, find_entries, parse_citation
from helpers import make_job, make_reference_block


def _start(line: int, entry: int, label: str | None = None) -> ReferenceStart:
    return {"line": line, "entry": entry, "label": label}


def _blocks(count: int, labels: list[str] | None = None) -> list[Block]:
    """`count` entries, one block each; a label is the entry's number unless `labels` is given."""
    return [
        make_reference_block(
            3 + i // 10,
            i % 10,
            f"[{i + 1}] Author{i + 1} Example. 2020. A made-up title number {i + 1}.",
            entry=i + 1,
            starts=[_start(0, i + 1, labels[i] if labels else str(i + 1))],
        )
        for i in range(count)
    ]


def _found(count: int, labels: list[str] | None = None) -> list[Entry]:
    return entries(_blocks(count, labels))


def _labels(found: list[Entry]) -> list[str | None]:
    return [e.label for e in found]


# --- parse_citation ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("citation", "labels"),
    [
        ("[13], [14]", ("13", "14")),
        ("[13],[14]", ("13", "14")),
        ("[13] and [14]", ("13", "14")),
        ("13 and 14", ("13", "14")),
        ("[28]\u2013[30]", ("28", "29", "30")),
        ("[28]\u2014[30]", ("28", "29", "30")),
        ("[28]-[30]", ("28", "29", "30")),
        ("[3, 5-7]", ("3", "5", "6", "7")),
        ("[3, 4, 3]", ("3", "4")),
        ("[5]-[3]", ("5", "3")),
        ("[1]-[200]", ("1", "200")),
        ("[1]-[101]", tuple(str(i) for i in range(1, 102))),
        ("[7]-[7]", ("7",)),
    ],
)
def test_group_labels(citation: str, labels: tuple[str, ...]) -> None:
    asked = parse_citation(citation)
    assert asked.by == BY_LABEL
    assert asked.labels == labels


@pytest.mark.parametrize(
    ("citation", "labels"),
    [("[12]", ("12",)), ("12", ("12",)), ("[Knu84]", ("Knu84",)), ("[ABC]", ("ABC",))],
)
def test_single_label_unchanged(citation: str, labels: tuple[str, ...]) -> None:
    asked = parse_citation(citation)
    assert (asked.by, asked.labels) == (BY_LABEL, labels)


def test_author_year_has_no_labels() -> None:
    asked = parse_citation("(Lewis et al., 2019)")
    assert asked.labels == ()
    assert asked.names == ("Lewis",)


def test_digits_with_words_are_not_a_group() -> None:
    with pytest.raises(CliError) as caught:
        parse_citation("[3, 5 and so on]")
    assert caught.value.code == 2


# --- find_entries (the six scenarios) -----------------------------------------------------------


def test_two_labels_with_a_comma() -> None:
    by, found = find_entries(_found(45), "[13], [14]")
    assert by == BY_LABEL
    assert _labels(found) == ["13", "14"]


def test_range_with_a_dash() -> None:
    by, found = find_entries(_found(45), "[28]\u2013[30]")
    assert by == BY_LABEL
    assert _labels(found) == ["28", "29", "30"]


def test_one_pair_of_brackets() -> None:
    _, found = find_entries(_found(45), "[3, 5-7]")
    assert _labels(found) == ["3", "5", "6", "7"]


def test_label_with_letters_stays_one_label() -> None:
    by, found = find_entries(_found(3, ["Ab12", "Knu84", "Zed01"]), "[Knu84]")
    assert by == BY_LABEL
    assert _labels(found) == ["Knu84"]


def test_a_label_no_entry_has() -> None:
    _, found = find_entries(_found(45), "[44], [46]")
    assert _labels(found) == ["44"]


def test_none_of_the_labels_exists() -> None:
    by, found = find_entries(_found(45), "[98], [99]")
    assert (by, found) == (BY_LABEL, [])


def test_rows_come_in_document_order_not_query_order() -> None:
    _, found = find_entries(_found(45), "[30], [2]")
    assert _labels(found) == ["2", "30"]


def test_range_over_100_is_two_labels() -> None:
    _, found = find_entries(_found(150), "[1]-[150]")
    assert _labels(found) == ["1", "150"]


def test_single_label_behaves_as_before() -> None:
    for citation in ("[12]", "12"):
        by, found = find_entries(_found(45), citation)
        assert (by, _labels(found)) == (BY_LABEL, ["12"])


# --- the command --------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _register(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setitem(COMMANDS, "reference", "analyze_document_axi.commands.reference")


def _page_records(blocks: list[Block]) -> list[PageRecord]:
    return [
        {
            "page": n,
            "label": None,
            "width": 432,
            "height": 648,
            "rotation": 0,
            "blocks": sum(1 for b in blocks if b["page"] == n),
        }
        for n in range(1, 9)
    ]


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, Any]:
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip()) if out.strip() else {}


def test_command_returns_the_rows_of_a_group(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _blocks(45)
    make_job(home, pages=_page_records(blocks), blocks=blocks)
    code, _, data = _run(["reference", "0123456789abcdef", "[3, 5-7]"], capsys)
    assert code == 0
    assert data["by"] == "label"
    assert [row["label"] for row in data["entries"]] == ["3", "5", "6", "7"]


def test_command_none_of_the_labels_exists(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _blocks(45)
    make_job(home, pages=_page_records(blocks), blocks=blocks)
    code, out, data = _run(["reference", "0123456789abcdef", "[98], [99]"], capsys)
    assert code == 0
    assert "0 of 45 reference entries match [98], [99]" in data["message"]
    assert "entries" not in data
    assert "[98], [99]" in out
    assert out.count("Run `") <= 4
