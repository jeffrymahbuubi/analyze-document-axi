"""A form: labels in a left column, values in a right column (add-redaction U7, rules R1 and R2).

Two invented forms run through the real commands (`index`, `redact`, `export`): one drawn as a
PDF, so that the reader forms its blocks (a label and its value become two lines of one block),
and one built by hand with a label block and a value block side by side. Every labelled value must
be gone from the redacted job, from the files of its export pack and from the redacted PDF; the
labels and the words around the values stay. Every name and number here is invented.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import contextlib
import io
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pymupdf
import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block, PageRecord, read_json
from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.redact.leak import measure
from analyze_document_axi.redact.types import EntityType
from helpers import Text, make_block, make_job, make_pdf

PERSON = "Budi Contoh"
HOLDER = "Jane Sample"
ACCOUNT = "1234 5678 9012"
ADDRESS = "Jl. Merdeka No. 5, Jakarta"
EMAIL = "budi.contoh@example.com"
PHONE = "0812 3456 7890"
CARD = "4111 1111 1111 1111"
VALUES: list[tuple[EntityType, str]] = [
    ("PERSON", PERSON),
    ("PERSON", HOLDER),
    ("ACCOUNT", ACCOUNT),
    ("ADDRESS", ADDRESS),
    ("EMAIL", EMAIL),
    ("PHONE", PHONE),
    ("CARD", CARD),
]
KEEP = [
    "Formulir Rekening / Account Form",
    "Nama / Name",
    "Nomor Rekening / Account Number",
    "Tabungan Prima -",
    "Jenis Rekening / Account Type",
    "Tabungan Biasa",
    "Alamat / Address",
    "Hormat kami,",
]
ROWS = [
    ("Nama / Name", PERSON),
    ("Account Holder", HOLDER),
    ("Nomor Rekening / Account Number", f"Tabungan Prima - {ACCOUNT}"),
    ("Alamat / Address", ADDRESS),
    ("Email", EMAIL),
    ("Telepon / Phone", PHONE),
    ("Nomor Kartu / Card Number", CARD),
    ("Jenis Rekening / Account Type", "Tabungan Biasa"),
]
JOB = "fedcba9876543210"


def _run(argv: list[str]) -> tuple[int, Any]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.run(argv)
    return code, toon_format.loads(out.getvalue().strip())


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():  # pyright: ignore[reportUnknownVariableType]
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:  # pyright: ignore[reportUnknownVariableType]
            yield from _strings(item)


def _checked(job: str, folder: Path, extra: list[str] | None = None) -> dict[str, Any]:
    """Redact `job`, export the result and measure the leak on the job and on the pack."""
    code, data = _run(["redact", job, *(extra or [])])
    assert code == 0, data
    jobs = Path(data["map"]).parent.parent
    texts = [
        text
        for path in sorted((jobs / data["redacted_job"]).rglob("*.json"))
        for text in _strings(read_json(path))
    ]
    pack = folder / "pack"
    assert _run(["export", data["redacted_job"], "--out", str(pack)])[0] == 0
    files = [p.read_text(encoding="utf-8") for p in sorted(pack.rglob("*")) if p.is_file()]
    return {
        "data": data,
        "job": measure(texts, VALUES),
        "pack": measure(files, VALUES),
        "texts": "\n".join(texts),
        "pack_text": "\n".join(files),
    }


def _form_pdf(folder: Path) -> Path:
    runs = [Text(72, 70, "Formulir Rekening / Account Form", "hebo", 14)]
    for number, (label, value) in enumerate(ROWS):
        runs += [Text(36, 120 + 18 * number, label), Text(230, 120 + 18 * number, value)]
    runs.append(Text(36, 330, f"Hormat kami, {PERSON}"))
    return make_pdf(folder / "form.pdf", [runs])


def _form_blocks() -> list[Block]:
    """The same form as a label block and a value block that stand side by side."""
    height = 14 * len(ROWS)
    return [
        make_block(
            1, 0, "Formulir Rekening / Account Form", kind="heading", bbox=(72, 60, 300, 74)
        ),
        make_block(1, 1, "\n".join(r[0] for r in ROWS), bbox=(72, 100, 212, 100 + height)),
        make_block(1, 2, "\n".join(r[1] for r in ROWS), bbox=(250, 100, 420, 100 + height)),
        make_block(1, 3, f"Hormat kami, {PERSON}", bbox=(72, 330, 300, 342)),
    ]


@pytest.fixture
def checked_pdf(home: Path, tmp_path: Path) -> dict[str, Any]:
    job, _, _ = index_pdf(_form_pdf(tmp_path / "pdf"))
    return _checked(job.id, tmp_path, ["--pdf-out", str(tmp_path / "out.pdf")])


@pytest.fixture
def checked_blocks(home: Path, tmp_path: Path) -> dict[str, Any]:
    blocks = _form_blocks()
    pages: list[PageRecord] = [
        {"page": 1, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 4}
    ]
    make_job(home, pages=pages, blocks=blocks, job_id=JOB)
    return _checked(JOB, tmp_path)


def _complete_leaks(run: dict[str, Any]) -> tuple[int, int]:
    return run["job"].complete, run["pack"].complete


def test_the_form_drawn_as_a_pdf_leaks_nothing(checked_pdf: dict[str, Any], tmp_path: Path) -> None:
    assert _complete_leaks(checked_pdf) == (0, 0)
    assert (checked_pdf["job"].partial, checked_pdf["pack"].partial) == (0, 0)
    assert checked_pdf["job"].values == len(VALUES)
    with pymupdf.open(tmp_path / "out.pdf") as doc:
        pdf_text = "\n".join(str(page.get_text()) for page in doc)
    assert measure([pdf_text], VALUES).complete == 0
    for text in (checked_pdf["texts"], checked_pdf["pack_text"], pdf_text):
        assert all(" ".join(keep.split()) in " ".join(text.split()) for keep in KEEP[:3])


def test_the_form_of_two_blocks_leaks_nothing(checked_blocks: dict[str, Any]) -> None:
    assert _complete_leaks(checked_blocks) == (0, 0)
    assert (checked_blocks["job"].partial, checked_blocks["pack"].partial) == (0, 0)
    assert checked_blocks["job"].values == len(VALUES)


@pytest.mark.parametrize("name", ["checked_pdf", "checked_blocks"])
def test_labels_and_the_words_around_a_value_stay(
    name: str, request: pytest.FixtureRequest
) -> None:
    run: dict[str, Any] = request.getfixturevalue(name)
    for text in (run["texts"], run["pack_text"]):
        squeezed = " ".join(text.split())
        for keep in KEEP:
            assert " ".join(keep.split()) in squeezed


@pytest.mark.parametrize("name", ["checked_pdf", "checked_blocks"])
def test_every_labelled_value_is_one_entity_of_its_type(
    name: str, request: pytest.FixtureRequest
) -> None:
    data = request.getfixturevalue(name)["data"]
    assert data["entities"] == len(VALUES)
    assert {row["type"]: row["values"] for row in data["types"]} == {
        "PERSON": 2,
        "ACCOUNT": 1,
        "ADDRESS": 1,
        "EMAIL": 1,
        "PHONE": 1,
        "CARD": 1,
    }
    assert data["self_check"] == f"0 of {len(VALUES)} values found in the redacted job"


def test_the_name_in_the_form_is_replaced_in_the_closing_line(
    checked_blocks: dict[str, Any],
) -> None:
    assert "Hormat kami, <PERSON_1>" in checked_blocks["texts"]
