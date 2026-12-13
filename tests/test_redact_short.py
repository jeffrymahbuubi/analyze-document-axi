"""Short values and placeholder numbers in the self-check of `redact` (add-redaction U7, rule R3).

The store lives in `tmp_path` only. Every name and number here is invented.
"""

import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import Block, PageRecord, Section, read_json
from analyze_document_axi.redact.types import Entity, Span, Unit
from helpers import make_block, make_job, make_table_block

JOB = "0123456789abcdef"
NAME = "Budi Contoh"
REDACTED = hashlib.sha256(f"redact|{(JOB * 4)[:64]}".encode()).hexdigest()[:16]


@pytest.fixture(autouse=True)
def _redact_registered(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setitem(COMMANDS, "redact", "analyze_document_axi.commands.redact")


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, Any]:
    code = cli.run(argv)
    raw = capsys.readouterr().out
    return code, raw, toon_format.loads(raw.strip())


def _pages(blocks: Sequence[Block]) -> list[PageRecord]:
    return [{"page": 1, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 4}]


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _replaces_nothing(
    blocks: Sequence[Block], sections: Sequence[Section], entities: Sequence[Entity]
) -> tuple[list[Block], list[Section]]:
    return list(blocks), list(sections)


class _Numbered:
    """A detector stand-in: `Persona<n>` words are persons, a lone `1000` is an account."""

    name = "model"
    pin: dict[str, str] | None = None  # set in __init__

    def __init__(self) -> None:
        self.pin = {"repo": "example/model", "sha": "a" * 40}

    def detect(self, units: Sequence[Unit]) -> list[list[Span]]:
        out: list[list[Span]] = []
        for unit in units:
            spans: list[Span] = []
            at = 0
            for word in unit.text.split(" "):
                if word.startswith("Persona"):
                    spans.append(Span(at, at + len(word), "PERSON", 0.9, "model"))
                elif word == "1000":
                    spans.append(Span(at, at + len(word), "ACCOUNT", 0.9, "model"))
                at += len(word) + 1
            out.append(spans)
        return out


def test_a_placeholder_number_is_not_a_remaining_value(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("analyze_document_axi.redact.model.load_detector", lambda: _Numbered())
    persons = " ".join(f"Persona{number}" for number in range(1, 1001))
    blocks = [make_block(1, 0, f"{persons} Ref 1000")]
    make_job(home, pages=_pages(blocks), blocks=blocks, job_id=JOB)
    code, _, data = _run(["redact", JOB, "--model"], capsys)
    assert code == 0
    assert data["entities"] == 1001
    assert data["self_check"] == "0 of 1001 values found in the redacted job"
    text = read_json(home / "jobs" / REDACTED / "blocks.json")[0]["text"]
    assert text.startswith("<PERSON_1> <PERSON_2>") and text.endswith(
        "<PERSON_1000> Ref <ACCOUNT_1>"
    )


def test_a_short_value_is_replaced_where_found_and_reported(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = make_table_block(
        1, 0, [["Nama", "Keterangan"], ["Ali", "Setoran"]], header_rows=1, top=100
    )
    blocks = [table, make_block(1, 1, "Ali membayar tagihan listrik", bbox=(72, 300, 300, 312))]
    make_job(home, pages=_pages(blocks), blocks=blocks, job_id=JOB)
    code, raw, data = _run(["redact", JOB], capsys)
    assert code == 0 and data["entities"] == 1
    assert data["self_check"] == "0 of 0 values found in the redacted job"
    assert data["not_checked"][-1] == (
        "1 short value (under 4 letters or digits) replaced only where it was found"
    )
    assert len(data["not_checked"]) == 4
    saved = read_json(home / "jobs" / REDACTED / "blocks.json")
    assert saved[0]["table"]["cells"][2]["text"] == "<PERSON_1>"
    assert saved[1]["text"] == "Ali membayar tagihan listrik"
    assert "Ali" not in raw.replace("Ali membayar", "")


def test_several_short_values_are_counted(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    table = make_table_block(
        1, 0, [["Nama", "Keterangan"], ["Ali", "Setoran"], ["Edi", "Setoran"]], header_rows=1
    )
    make_job(home, pages=_pages([table]), blocks=[table], job_id=JOB)
    _, _, data = _run(["redact", JOB], capsys)
    assert data["not_checked"][-1] == (
        "2 short values (under 4 letters or digits) replaced only where found"
    )


def test_a_long_value_that_would_remain_fails_even_beside_a_short_one(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    table = make_table_block(
        1, 0, [["Nama", "Keterangan"], ["Ali", "Setoran"], [NAME, "Setoran"]], header_rows=1
    )
    make_job(home, pages=_pages([table]), blocks=[table], job_id=JOB)
    monkeypatch.setattr("analyze_document_axi.commands.redact.redact_artifacts", _replaces_nothing)
    before = _tree(home)
    code, raw, data = _run(["redact", JOB], capsys)
    assert code == 1
    assert "self-check failed: 1 of 1 detected values would still stand" in data["error"]
    assert NAME not in raw
    assert _tree(home) == before
