"""The invented documents of `tests/redaction_fixtures.py` (add-redaction, U1).

They are the measuring stick of every later redaction test, so they are checked here: the gold
composition of the design, values with a valid structure, keep strings that no value touches, a
deterministic PDF with the extras, and the text layer that still holds every value after `index`
(the baseline before any redaction).
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import re
from collections import Counter
from pathlib import Path

import pymupdf
import pytest

from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.redact.leak import measure, normalize
from analyze_document_axi.redact.types import TEXT_TYPES
from redaction_fixtures import Fixture, dev_fixtures, fixture_pdf, gold_values

FIXTURES = dev_fixtures()
IDS = [f.name for f in FIXTURES]
STATEMENT_GOLD = {
    "PERSON": 2,
    "ADDRESS": 1,
    "ACCOUNT": 2,
    "CARD": 1,
    "PHONE": 1,
    "EMAIL": 1,
    "NIK": 1,
    "NPWP": 1,
    "ID": 1,
}
LETTER_GOLD = {
    "PERSON": 2,
    "ADDRESS": 1,
    "BIRTH": 1,
    "NIK": 1,
    "NPWP": 1,
    "PHONE": 1,
    "EMAIL": 1,
    "ACCOUNT": 1,
}


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, char in enumerate(reversed(digits)):
        n = int(char) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def nik_structure_ok(digits: str) -> bool:
    return (
        len(digits) == 16
        and 11 <= int(digits[0:2]) <= 97
        and (1 <= int(digits[6:8]) <= 31 or 41 <= int(digits[6:8]) <= 71)
        and 1 <= int(digits[8:10]) <= 12
        and digits[12:] != "0000"
    )


def digits_of(value: str) -> str:
    return re.sub(r"\D", "", value)


def test_four_fixtures_in_the_frozen_order() -> None:
    assert IDS == ["statement-id", "statement-en", "letter-id", "letter-en"]
    assert [(f.lang, f.kind) for f in FIXTURES] == [
        ("id", "statement"),
        ("en", "statement"),
        ("id", "letter"),
        ("en", "letter"),
    ]


def test_counts_of_values_and_labelled_values() -> None:
    assert [len(gold_values(f)) for f in FIXTURES] == [11, 11, 9, 9]
    assert [sum(g.labelled for g in f.gold) for f in FIXTURES] == [10, 10, 7, 7]
    assert sum(len(gold_values(f)) for f in FIXTURES) == 40
    assert sum(g.labelled for f in FIXTURES for g in f.gold) == 34


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_gold_composition_per_document(fixture: Fixture) -> None:
    expected = STATEMENT_GOLD if fixture.kind == "statement" else LETTER_GOLD
    assert dict(Counter(g.type for g in fixture.gold)) == expected
    assert len(fixture.gold) == len(gold_values(fixture))  # no value twice
    unlabelled = [(g.type) for g in fixture.gold if not g.labelled]
    assert sorted(unlabelled) == (
        ["PERSON"] if fixture.kind == "statement" else ["ADDRESS", "PERSON"]
    )


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_every_value_is_inside_a_run_of_its_page(fixture: Fixture) -> None:
    for gold in fixture.gold:
        runs = [run.text for run in fixture.pages[gold.page - 1]]
        assert gold.value in gold.run
        assert gold.run in runs
        assert (gold.context != "") == (fixture.kind == "statement" and gold.page == 2)


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_a_cell_value_names_the_column_it_stands_in(fixture: Fixture) -> None:
    cells = [g for g in fixture.gold if g.context]
    assert all(g.context in {"Keterangan", "Description"} for g in cells)
    assert len(cells) == (2 if fixture.kind == "statement" else 0)


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_keep_strings_stand_on_the_pages_and_no_value_touches_them(fixture: Fixture) -> None:
    text = "\n".join(run.text for page in fixture.pages for run in page)
    assert len(fixture.keep) >= 20
    assert all(piece in text for piece in fixture.keep)
    result = measure(fixture.keep, gold_values(fixture), fixture.public_words)
    assert (result.complete, result.partial) == (0, 0)


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_values_share_no_word_and_no_digit_run(fixture: Fixture) -> None:
    """Else a value left unredacted would show up as a partial leak of another."""
    values = gold_values(fixture)
    words: Counter[str] = Counter()
    runs: Counter[str] = Counter()
    for type, value in values:
        norm = normalize(value, type)
        if type in TEXT_TYPES:
            found = {w for w in re.findall(r"[^\W\d_]{4,}", norm) if w not in fixture.public_words}
            words.update(found)
        else:
            runs.update({norm[i : i + 6] for i in range(len(norm) - 5)})
    assert [w for w, n in words.items() if n > 1] == []
    assert [r for r, n in runs.items() if n > 1] == []


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_numbers_have_a_valid_structure(fixture: Fixture) -> None:
    for gold in fixture.gold:
        digits = digits_of(gold.value)
        if gold.type == "CARD":
            assert 13 <= len(digits) <= 19 and luhn_ok(digits)
            assert not nik_structure_ok(digits)  # a card must not read as a NIK
        elif gold.type == "NIK":
            assert nik_structure_ok(digits)
        elif gold.type == "NPWP":
            assert re.fullmatch(r"\d\d\.\d{3}\.\d{3}\.\d-\d{3}\.\d{3}", gold.value)
            assert luhn_ok(digits[:9])
        elif gold.type in ("ACCOUNT", "PHONE", "ID"):
            # no accidental card or NIK: another type would claim the number
            assert not (13 <= len(digits) <= 19 and luhn_ok(digits))
            assert not nik_structure_ok(digits)


def test_every_nik_matches_a_birth_date_of_a_letter() -> None:
    """The letters give a birth date; their NIK carries the same day, month and year."""
    months = {"Maret": 3, "April": 4}
    for fixture in FIXTURES:
        if fixture.kind != "letter":
            continue
        nik = next(g.value for g in fixture.gold if g.type == "NIK")
        birth = next(g.value for g in fixture.gold if g.type == "BIRTH")
        day, month, year = re.findall(r"(\d+) (\w+) (\d{4})", birth)[0]
        assert nik[6:12] == f"{int(day):02d}{months[month]:02d}{year[2:]}"


def test_fixture_pdf_is_deterministic(tmp_path: Path) -> None:
    for fixture in FIXTURES:
        first = fixture_pdf(tmp_path / "one", fixture).read_bytes()
        second = fixture_pdf(tmp_path / "two", fixture).read_bytes()
        assert first == second
        assert fixture_pdf(tmp_path / "plain", fixture, extras=False).read_bytes() != first


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_extras_carry_the_holders_name(fixture: Fixture, tmp_path: Path) -> None:
    holder = next(g.value for g in fixture.gold if g.type == "PERSON")
    with pymupdf.open(fixture_pdf(tmp_path, fixture)) as doc:
        meta = doc.metadata or {}
        assert holder in meta["title"]
        assert meta["author"] == holder
        assert [row[1] for row in doc.get_toc()] == [f"Account of {holder}"]
        assert sum(len(page.get_links()) for page in doc) == 1
        assert sum(len(list(page.annots())) for page in doc) == 1
        assert doc.embfile_count() == 1
        assert holder.encode() in doc.embfile_get(0)
        assert doc.page_count == len(fixture.pages)


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_without_extras_the_pdf_is_plain(fixture: Fixture, tmp_path: Path) -> None:
    with pymupdf.open(fixture_pdf(tmp_path, fixture, extras=False)) as doc:
        meta = doc.metadata or {}
        assert not meta["title"] and not meta["author"]
        assert doc.get_toc() == []
        assert sum(len(page.get_links()) for page in doc) == 0
        assert sum(len(list(page.annots())) for page in doc) == 0
        assert doc.embfile_count() == 0


@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_index_keeps_every_value_findable(fixture: Fixture, home: Path, tmp_path: Path) -> None:
    """Before any redaction the text layer holds all values: the baseline of the leak measure."""
    job, _, _ = index_pdf(fixture_pdf(tmp_path, fixture))
    blocks = job.blocks()
    texts: list[str] = []
    for block in blocks:
        texts.append(block["text"])
        table = block["table"]
        if table is not None:
            texts.extend(cell["text"] for cell in table["cells"])
    values = gold_values(fixture)
    result = measure(texts, values)
    assert (result.values, result.complete, result.partial) == (len(values), len(values), 0)
    flat = [" ".join(text.split()) for text in texts]
    assert all(any(" ".join(piece.split()) in text for text in flat) for piece in fixture.keep)
    tables = [b for b in blocks if b["kind"] == "table"]
    assert len(tables) == (1 if fixture.kind == "statement" else 0)


@pytest.mark.parametrize("fixture", FIXTURES[:2], ids=IDS[:2])
def test_statement_cell_values_stand_in_their_column(
    fixture: Fixture, home: Path, tmp_path: Path
) -> None:
    job, _, _ = index_pdf(fixture_pdf(tmp_path, fixture))
    (table_block,) = [b for b in job.blocks() if b["kind"] == "table"]
    table = table_block["table"]
    assert table is not None
    for gold in (g for g in fixture.gold if g.context):
        column = table["columns"].index(gold.context)
        assert [c for c in table["cells"] if c["col"] == column and c["text"] == gold.run]
