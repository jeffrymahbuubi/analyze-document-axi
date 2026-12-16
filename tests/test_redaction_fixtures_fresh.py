"""The `fresh` documents, the line builder and the mechanical checker of fixture files.

`Line`/`line_fixture` draw documents from lines; `fresh_fixtures()` is the third redaction set
(six invented documents, text frozen); `check_fixture_file` reports mechanical errors of a JSON
file of documents without running any detector.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import copy
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi.pipeline import index_pdf
from analyze_document_axi.redact.leak import measure
from redaction_fixtures import Fixture, gold_values
from redaction_fixtures_fresh import fresh_fixtures
from redaction_fixtures_lines import (
    Line,
    check_fixture_file,
    line_fixture,
    line_fixture_pdf,
    load_fixtures,
    load_how,
)

FRESH = fresh_fixtures()
IDS = [f.name for f in FRESH]
FRESH_DIGEST = "46a648a7584b5f0cf85bf2b90b535092af7040ba4649ef56346d72e4747b5d4e"


def digest(fixtures: list[Fixture]) -> str:
    """One hash over every run, value, label flag, keep string and public word."""
    sha = hashlib.sha256()
    for fixture in fixtures:
        sha.update(f"{fixture.name}|{fixture.lang}|{fixture.kind}\n".encode())
        for run in fixture.pages[0]:
            sha.update(f"run|{run.x}|{run.y}|{run.font}|{run.size}|{run.text}\n".encode())
        for gold in fixture.gold:
            sha.update(f"gold|{gold.type}|{gold.value}|{gold.page}|{gold.labelled}\n".encode())
        sha.update(("keep|" + "|".join(fixture.keep) + "\n").encode())
        sha.update(("public|" + "|".join(sorted(fixture.public_words)) + "\n").encode())
    return sha.hexdigest()


# --- the line builder ----------------------------------------------------------------------------


def test_line_fixture_draws_rows_and_marks_values(tmp_path: Path) -> None:
    lines = [
        Line("Title\nsecond printed line", keep=("Title",)),
        Line("Name: Zed Ardent", (("PERSON", "Zed Ardent", True),), ("Name:",)),
        Line(
            "Phone: +44 20 7946 0000", (("PHONE", "+44 20 7946 0000", True),), x=250, same_row=True
        ),
        Line("Closing words", keep=("Closing",)),
    ]
    fixture = line_fixture("demo", "en", lines, public=["zed"])
    assert (fixture.name, fixture.lang, fixture.kind) == ("demo", "en", "letter")
    assert [(r.x, r.y, r.text) for r in fixture.pages[0]] == [
        (50.0, 60.0, "Title\nsecond printed line"),
        (50.0, 90.0, "Name: Zed Ardent"),
        (250.0, 90.0, "Phone: +44 20 7946 0000"),
        (50.0, 108.0, "Closing words"),
    ]
    assert len(fixture.pages) == 1
    assert [(g.type, g.value, g.page, g.labelled, g.run) for g in fixture.gold] == [
        ("PERSON", "Zed Ardent", 1, True, "Name: Zed Ardent"),
        ("PHONE", "+44 20 7946 0000", 1, True, "Phone: +44 20 7946 0000"),
    ]
    assert fixture.keep == ["Title", "Name:", "Closing"]
    assert fixture.public_words == frozenset({"zed"})
    first = line_fixture_pdf(tmp_path / "one", fixture).read_bytes()
    assert line_fixture_pdf(tmp_path / "two", fixture).read_bytes() == first


def test_line_fixture_refuses_a_string_outside_its_line() -> None:
    with pytest.raises(ValueError, match="value"):
        line_fixture("x", "en", [Line("Name: A", (("PERSON", "Other", True),))])
    with pytest.raises(ValueError, match="keep"):
        line_fixture("x", "en", [Line("Name: A", keep=("Other",))])


# --- the fresh set -------------------------------------------------------------------------------


def test_six_documents_in_the_frozen_order() -> None:
    assert IDS == [
        "fresh-email-en",
        "fresh-form-id",
        "fresh-agreement-id",
        "fresh-invoice-en",
        "fresh-complaint-id",
        "fresh-hr-en",
    ]
    assert [f.lang for f in FRESH] == ["en", "id", "id", "en", "id", "en"]
    assert {f.kind for f in FRESH} == {"letter"}


def test_counts_of_values_labelled_values_and_keep_strings() -> None:
    assert [len(gold_values(f)) for f in FRESH] == [7, 6, 5, 6, 4, 6]
    assert [sum(g.labelled for g in f.gold) for f in FRESH] == [4, 6, 2, 4, 2, 4]
    assert [len(f.keep) for f in FRESH] == [10, 10, 9, 9, 8, 10]
    assert [len(f.gold) for f in FRESH] == [len(gold_values(f)) for f in FRESH]
    assert sum(len(gold_values(f)) for f in FRESH) == 34
    assert sum(g.labelled for f in FRESH for g in f.gold) == 22
    assert sum(len(f.keep) for f in FRESH) == 56


def test_public_words_and_runs_are_the_frozen_ones() -> None:
    assert [sorted(f.public_words) for f in FRESH] == [[], ["surabaya"], [], [], [], []]
    assert [len(f.pages[0]) for f in FRESH] == [7, 10, 8, 9, 6, 8]
    assert digest(FRESH) == FRESH_DIGEST


@pytest.mark.parametrize("fixture", FRESH, ids=IDS)
def test_keep_strings_stand_in_the_runs_and_no_value_touches_them(fixture: Fixture) -> None:
    text = "\n".join(run.text for run in fixture.pages[0])
    assert all(piece in text for piece in fixture.keep)
    assert all(g.value in g.run and g.run in text for g in fixture.gold)
    result = measure(fixture.keep, gold_values(fixture), fixture.public_words)
    assert (result.complete, result.partial) == (0, 0)


@pytest.mark.parametrize("fixture", FRESH, ids=IDS)
def test_index_keeps_every_value_findable_complete(
    fixture: Fixture, home: Path, tmp_path: Path
) -> None:
    job, _, _ = index_pdf(line_fixture_pdf(tmp_path, fixture))
    texts: list[str] = []
    for block in job.blocks():
        texts.append(block["text"])
        table = block["table"]
        if table is not None:
            texts.extend(cell["text"] for cell in table["cells"])
    values = gold_values(fixture)
    result = measure(texts, values)
    assert (result.values, result.complete, result.partial) == (len(values), len(values), 0)
    flat = [" ".join(text.split()) for text in texts]
    assert all(any(" ".join(piece.split()) in text for text in flat) for piece in fixture.keep)


# --- the file loader and the checker -------------------------------------------------------------


def good_file() -> dict[str, Any]:
    """Two small documents that pass the mechanical checks (not the composition of a full set)."""

    def value(type: str, text: str, how: str) -> dict[str, Any]:
        return {"type": type, "value": text, "how": how, "labelled": how != "text"}

    form = {
        "name": "blind-form-en",
        "lang": "en",
        "kind": "form",
        "public_words": [],
        "lines": [
            {"text": "APPLICATION FORM", "keep": ["APPLICATION FORM"]},
            {
                "text": "Full name: Alice Ridgeway",
                "values": [value("PERSON", "Alice Ridgeway", "label")],
                "keep": ["Full name:"],
            },
            {
                "text": "Card: 4111 1111 1111 1111",
                "values": [value("CARD", "4111 1111 1111 1111", "shape")],
                "keep": ["Card:"],
            },
            {"text": "Application fee: 25.00", "keep": ["Application fee: 25.00"]},
            {
                "text": "Please write to Boris Venkataraman about it.",
                "values": [value("PERSON", "Boris Venkataraman", "text")],
                "keep": ["Please write to", "about it."],
            },
        ],
    }
    cells = [(50, "Nama"), (170, "Tanggal"), (290, "Jumlah")]
    rows = [
        ("Hendra Gunawan", "01/12/2026", "150.000,00"),
        ("Budi", "02/12/2026", "75.500,00"),
        ("Sari", "03/12/2026", "20.000,00"),
    ]
    statement_lines: list[dict[str, Any]] = [
        {"text": "REKENING KORAN", "keep": ["REKENING KORAN"]},
        {
            "text": "NIK: 3578014904850003",
            "values": [value("NIK", "3578014904850003", "label")],
            "keep": ["NIK:"],
        },
    ]
    for number, (x, head) in enumerate(cells):
        statement_lines.append({"text": head, "x": x, "same_row": number > 0, "keep": [head]})
    for row in rows:
        for number, (x, _) in enumerate(cells):
            line: dict[str, Any] = {"text": row[number], "x": x, "same_row": number > 0}
            if row[0] == "Hendra Gunawan" and number == 0:
                line["values"] = [value("PERSON", "Hendra Gunawan", "column")]
            else:
                line["keep"] = [row[number]]
            statement_lines.append(line)
    statement = {
        "name": "blind-statement-id",
        "lang": "id",
        "kind": "statement",
        "public_words": [],
        "lines": statement_lines,
    }
    return {"documents": [form, statement]}


def write(tmp_path: Path, data: Any, name: str = "file.json") -> Path:
    path = tmp_path / name
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def test_a_good_file_loads_and_passes_the_checker(tmp_path: Path) -> None:
    path = write(tmp_path, good_file())
    assert check_fixture_file(path, tmp_path / "work", composition=False) == []
    fixtures = load_fixtures(path)
    assert [f.name for f in fixtures] == ["blind-form-en", "blind-statement-id"]
    assert [len(f.gold) for f in fixtures] == [3, 2]
    assert [sum(g.labelled for g in f.gold) for f in fixtures] == [2, 2]
    assert [f.kind for f in fixtures] == ["letter", "letter"]
    how = load_how(path)
    assert how[("blind-form-en", "CARD", "4111 1111 1111 1111")] == "shape"
    assert how[("blind-statement-id", "PERSON", "Hendra Gunawan")] == "column"
    assert len(how) == 5
    table = [r for r in fixtures[1].pages[0] if r.text == "Tanggal"]
    assert [(r.x, r.y) for r in table] == [(170.0, 96.0)]


def test_the_checker_runs_a_second_time_on_the_same_folder(tmp_path: Path) -> None:
    path = write(tmp_path, good_file())
    assert check_fixture_file(path, tmp_path / "work", composition=False) == []
    assert check_fixture_file(path, tmp_path / "work", composition=False) == []


def test_a_short_file_fails_the_composition_of_a_full_set(tmp_path: Path) -> None:
    errors = check_fixture_file(write(tmp_path, good_file()), tmp_path / "work")
    assert any(e.startswith("blind-form-en:") and "printed lines" in e for e in errors)
    assert any(e.startswith("set:") and "12 documents" in e for e in errors)
    assert any(e.startswith("set:") and "PASSPORT" in e for e in errors)


Mutation = Callable[[dict[str, Any]], object]


def form(data: dict[str, Any]) -> dict[str, Any]:
    return data["documents"][0]


def extra(data: dict[str, Any], line: dict[str, Any]) -> None:
    form(data)["lines"].append(line)


def value_of(type: str, text: str, how: str = "label") -> dict[str, Any]:
    return {"type": type, "value": text, "how": how, "labelled": how != "text"}


BROKEN: dict[str, tuple[Mutation, str]] = {
    "bad lang": (lambda d: form(d).update(lang="fr"), "`lang`"),
    "bad kind": (lambda d: form(d).update(kind="poster"), "`kind`"),
    "bad type": (
        lambda d: extra(d, {"text": "Z: x", "values": [value_of("COLOUR", "x")]}),
        "known type",
    ),
    "bad how": (
        lambda d: extra(d, {"text": "Z: x", "values": [{**value_of("ID", "x"), "how": "guess"}]}),
        "`how`",
    ),
    "same_row first": (lambda d: form(d)["lines"][0].update(same_row=True), "`same_row`"),
    "x not a number": (lambda d: form(d)["lines"][0].update(x="left"), "`x`"),
    "empty lines": (lambda d: form(d).update(lines=[]), "`lines`"),
    "name twice": (lambda d: d["documents"][1].update(name="blind-form-en"), "used twice"),
    "value outside its line": (
        lambda d: extra(d, {"text": "Z: x", "values": [value_of("ID", "ABC-4455")]}),
        "is not in the line",
    ),
    "keep outside its line": (
        lambda d: form(d)["lines"][0].update(keep=["APPLICATION FORM", "elsewhere"]),
        "keep string",
    ),
    "value listed twice": (
        lambda d: extra(
            d, {"text": "Again: Alice Ridgeway", "values": [value_of("PERSON", "Alice Ridgeway")]}
        ),
        "listed twice",
    ),
    "labelled does not match how": (
        lambda d: form(d)["lines"][1]["values"][0].update(labelled=False),
        "`labelled` must be",
    ),
    "card fails Luhn": (
        lambda d: form(d)["lines"][2].update(
            text="Card: 4111 1111 1111 1112",
            values=[value_of("CARD", "4111 1111 1111 1112", "shape")],
        ),
        "Luhn",
    ),
    "nik without structure": (
        lambda d: extra(d, {"text": "NIK: 1234", "values": [value_of("NIK", "1234")]}),
        "NIK",
    ),
    "iban fails mod 97": (
        lambda d: extra(
            d,
            {
                "text": "IBAN: GB82 WEST 1234 5698 7654 33",
                "values": [value_of("IBAN", "GB82 WEST 1234 5698 7654 33", "shape")],
            },
        ),
        "mod-97",
    ),
    "two values share a word": (
        lambda d: extra(
            d,
            {
                "text": "Cc: Carol Ridgeway",
                "values": [value_of("PERSON", "Carol Ridgeway")],
            },
        ),
        "more than one value",
    ),
    "two values share digits": (
        lambda d: (
            extra(
                d,
                {
                    "text": "Account: 1234567890",
                    "values": [value_of("ACCOUNT", "1234567890")],
                },
            )
            or extra(
                d,
                {
                    "text": "Other: 9234567891",
                    "values": [value_of("ACCOUNT", "9234567891")],
                },
            )
        ),
        "digit run",
    ),
    "keep holds a value": (
        lambda d: form(d)["lines"][1].update(keep=["Full name: Alice Ridgeway"]),
        "text to keep",
    ),
    "page overflows": (
        lambda d: [extra(d, {"text": f"Filler line {n}"}) for n in range(40)],
        "last baseline",
    ),
    "value lost by the page": (
        lambda d: extra(
            d,
            {
                "text": "Id: QX-7788-ZZ",
                "x": 900,
                "values": [value_of("ID", "QX-7788-ZZ")],
            },
        ),
        "after index",
    ),
    "statement without a table": (
        lambda d: [line.update(same_row=False) for line in d["documents"][1]["lines"]],
        "tables",
    ),
}


@pytest.mark.parametrize("case", list(BROKEN), ids=list(BROKEN))
def test_each_error_class_names_its_document(case: str, tmp_path: Path) -> None:
    mutate, expected = BROKEN[case]
    data = good_file()
    before = copy.deepcopy(data)
    mutate(data)
    assert data != before
    errors = check_fixture_file(write(tmp_path, data), tmp_path / "work", composition=False)
    hits = [e for e in errors if expected in e]
    assert hits, errors
    names = {d["name"] for d in data["documents"]}
    assert all(e.split(":")[0] in names or e.startswith("document") for e in hits), hits


@pytest.mark.parametrize("content", ["{", "[]", '{"documents": []}', '{"documents": [1]}'])
def test_a_file_that_is_no_list_of_documents_is_reported(content: str, tmp_path: Path) -> None:
    errors = check_fixture_file(write(tmp_path, content), tmp_path / "work")
    assert errors != []
    with pytest.raises(ValueError):
        load_fixtures(write(tmp_path, content, "again.json"))


def test_a_missing_file_is_reported(tmp_path: Path) -> None:
    assert check_fixture_file(tmp_path / "none.json", tmp_path / "work") != []


# --- a full set of twelve documents ---------------------------------------------------------------


def word(prefix: str, number: int, suffix: str) -> str:
    """An invented word, different for every number (names and towns of the generated set)."""
    return f"{prefix}{chr(97 + number % 26)}{chr(97 + number // 26)}{suffix}"


def luhn_card(base: str) -> str:
    total = sum(
        (n - 9 if n > 9 else n)
        for i, c in enumerate(reversed(base))
        for n in [int(c) * (2 if i % 2 == 0 else 1)]
    )
    return base + str((10 - total % 10) % 10)


def invented(type: str, d: int, j: int) -> str:
    """A value of `type` that is valid by structure and shares no word or digit run in a set."""
    seed = d * 7 + j
    return {
        "PERSON": f"{word('Ka', seed, 'ra')} {word('Mu', seed, 'dana')}",
        "ADDRESS": f"Jalan {word('Lo', seed, 'r')} {10 + seed}, {word('Ta', seed, 'b')} {seed:05d}",
        "BIRTH": f"{word('Se', seed, 'mang')}, {1 + seed % 27} Maret {1960 + seed % 40}",
        "NIK": f"357801{1 + d:02d}{1 + j:02d}85{1001 + seed}",
        "NPWP": f"{(seed * 7919 + 100000003) % 10**15:015d}",
        "PASSPORT": f"C{(seed * 104729 + 3000007) % 10**7:07d}",
        "ACCOUNT": f"{(seed * 8191 + 7300111) % 10**10:010d}",
        "CARD": luhn_card(f"{(seed * 104729 + 411111111111) % 10**15:015d}"),
        "PHONE": f"+62 812 {seed % 90 + 10:02d}{seed * 37 % 90 + 10:02d} {seed * 53 % 9000 + 1000}",
        "EMAIL": f"person{seed}x@example.org",
        "ID": f"CUS-{seed * 977 + 1234:06d}",
    }[type]


def full_set() -> dict[str, Any]:
    types = ["PERSON", "ADDRESS", "BIRTH", "NIK", "NPWP", "PASSPORT"]
    types += ["ACCOUNT", "CARD", "PHONE", "EMAIL", "ID"]
    documents: list[dict[str, Any]] = []
    for d, (kind, lang) in enumerate(
        (k, la)
        for k in ("form", "statement", "invoice", "letter", "message", "record")
        for la in ("id", "en")
    ):
        lines: list[dict[str, Any]] = [
            {"text": f"TITLE OF {kind.upper()}", "keep": [f"TITLE OF {kind.upper()}"]}
        ]
        for j in range(7):
            type, how = types[(d * 7 + j) % 11], "label" if j < 5 else "text"
            value = invented(type, d, j)
            text = f"Field {j}: {value}" if j < 5 else f"Please contact {value} soon"
            lines.append(
                {
                    "text": text,
                    "values": [value_of(type, value, how)],
                    "keep": [f"Field {j}:" if j < 5 else "Please contact"],
                }
            )
        lines += [
            {"text": "Total due: 1.250.000", "keep": ["Total due: 1.250.000"]},
            {"text": "Fee: 12.50 only", "keep": ["Fee: 12.50"]},
        ]
        lines += [
            {"text": f"Plain note {n} for the file", "keep": [f"Plain note {n} for the file"]}
            for n in range(4)
        ]
        if kind == "statement":
            for row in [
                ("Date", "Item", "Amount"),
                ("01/12", "Coffee", "45.000"),
                ("02/12", "Books", "80.000"),
                ("03/12", "Fuel", "60.000"),
            ]:
                lines += [
                    {"text": cell, "x": 50 + 120 * c, "same_row": c > 0, "keep": [cell]}
                    for c, cell in enumerate(row)
                ]
        documents.append(
            {
                "name": f"blind-{kind}-{lang}",
                "lang": lang,
                "kind": kind,
                "public_words": [],
                "lines": lines,
            }
        )
    return {"documents": documents}


def test_a_full_set_passes_the_composition_of_the_brief(tmp_path: Path) -> None:
    path = write(tmp_path, full_set())
    assert check_fixture_file(path, tmp_path / "work") == []
    assert len(load_fixtures(path)) == 12
    assert len(load_how(path)) == 84
